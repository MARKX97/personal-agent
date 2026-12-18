"""给模型套一层上下文预算：每次调用前估算输入，超出预算时先裁剪，再交给真正的模型。"""

import logging
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import ensure_config
from pydantic import ConfigDict

from knowledge_assistant.ai.agent.context import estimate_messages, fit_to_budget

logger = logging.getLogger(__name__)


class BudgetedChatModel(BaseChatModel):
    """对外是一个聊天模型；对内把每次调用的输入裁剪到预算以内。

    裁剪只影响交给模型的那份内容，图状态里的消息保持完整，所以最终回答和引用校验
    用的仍是未裁剪的证据。
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    inner: Any
    budget: int
    keep_chars: int
    history_count: int = 0
    # 每次模型调用返回后收到这条 AIMessage（带 usage_metadata），用于在调用发生时立刻累计用量
    on_model_call: Any = None
    # 本次问答到目前为止：单次输入的最大估算值、被裁剪的调用次数、真实输入超过估算值的调用次数
    max_input_estimate: int = 0
    trimmed_calls: int = 0
    underestimated_calls: int = 0
    _bound: Any = None

    def __init__(self, inner: Any, **kwargs: Any) -> None:
        super().__init__(inner=inner, **kwargs)

    @property
    def _llm_type(self) -> str:
        return "budgeted-chat-model"

    def bind_tools(
        self, tools: Any, *, tool_choice: Any = None, **kwargs: Any
    ) -> "BudgetedChatModel":
        bound = self.inner.bind_tools(tools, tool_choice=tool_choice, **kwargs)
        object.__setattr__(self, "_bound", bound)
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self._bound is None:
            raise RuntimeError("BudgetedChatModel 需要先调用 bind_tools")
        result = fit_to_budget(messages, self.budget, self.keep_chars, self.history_count)
        estimate = estimate_messages(result.messages)
        self.max_input_estimate = max(self.max_input_estimate, estimate)
        if result.trimmed:
            self.trimmed_calls += 1
        # 必须经由 invoke 调用已绑定工具的模型：直接调用内部的 _generate 不会带上 bind_tools
        # 绑定的工具定义，模型就看不到工具、也不会调用它们
        # 回调管理器不向下传递：用量从返回的消息里读取，不依赖回调
        response = self._bound.invoke(result.messages, ensure_config(), stop=stop, **kwargs)
        if not isinstance(response, AIMessage):
            raise TypeError(f"模型返回的不是 AIMessage: {type(response)}")
        chat_result = ChatResult(
            generations=[
                ChatGeneration(message=response, generation_info=response.response_metadata)
            ]
        )
        if self.on_model_call is not None:
            self.on_model_call(response)
        usage = response.usage_metadata
        if usage and int(usage.get("input_tokens", 0)) > estimate:
            # 估算值应当是上界；真实输入超过估算值说明公式需要重新校准
            self.underestimated_calls += 1
            logger.warning(
                "token_estimate_too_low",
                extra={"input_tokens": usage["input_tokens"], "estimate": estimate},
            )
        return chat_result

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        """异步流式调用已绑定的模型，同时复用预算裁剪和用量统计。"""
        if self._bound is None:
            raise RuntimeError("BudgetedChatModel 需要先调用 bind_tools")
        result = fit_to_budget(messages, self.budget, self.keep_chars, self.history_count)
        estimate = estimate_messages(result.messages)
        self.max_input_estimate = max(self.max_input_estimate, estimate)
        if result.trimmed:
            self.trimmed_calls += 1

        full_chunk: AIMessageChunk | None = None
        async for chunk in self._bound.astream(
            result.messages, ensure_config(), stop=stop, **kwargs
        ):
            if not isinstance(chunk, AIMessageChunk):
                raise TypeError(f"模型流返回的不是 AIMessageChunk: {type(chunk)}")
            full_chunk = chunk if full_chunk is None else full_chunk + chunk
            yield ChatGenerationChunk(message=chunk, text=str(chunk.content))

        if full_chunk is not None:
            usage = full_chunk.usage_metadata
            if usage and int(usage.get("input_tokens", 0)) > estimate:
                self.underestimated_calls += 1
                logger.warning(
                    "token_estimate_too_low",
                    extra={"input_tokens": usage["input_tokens"], "estimate": estimate},
                )
            if self.on_model_call is not None:
                self.on_model_call(full_chunk)
