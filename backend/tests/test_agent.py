import asyncio
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    ToolMessage,
)

from knowledge_assistant.ai.agent import service
from knowledge_assistant.ai.agent.budget import BudgetedChatModel
from knowledge_assistant.ai.agent.context import CURRENT_QUESTION_ID, estimate_messages
from knowledge_assistant.ai.retrieval.search import RetrievedChunk
from knowledge_assistant.config import Settings


def test_agent_runs_search_tool_and_returns_citation(monkeypatch: Any) -> None:
    chunk = RetrievedChunk(1, "JS", "JS.md", "异步", "防抖实现", 0.1)
    monkeypatch.setattr(service, "get_connection", lambda _: nullcontext(object()))
    monkeypatch.setattr(service, "search_chunks", lambda *args, **kwargs: [chunk])

    class FakeToolCallingModel(GenericFakeChatModel):
        def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
            return self

    fake_model = FakeToolCallingModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "search_notes",
                            "args": {"query": "防抖"},
                            "id": "call-search",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(content="防抖应在停止触发后执行。[1]"),
            ]
        )
    )
    monkeypatch.setattr(service, "ChatOpenAI", lambda **kwargs: fake_model)
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")

    result = service.ask_agent(settings, "防抖怎么实现？")

    assert result["answer"] == "防抖应在停止触发后执行。[1]"
    assert result["citations"] == [chunk]
    assert result["tool_calls"] == [{"tool": "search_notes", "input": "防抖"}]


def test_agent_rejects_empty_question() -> None:
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")

    try:
        service.ask_agent(settings, "  ")
    except ValueError as exc:
        assert str(exc) == "问题不能为空"
    else:
        raise AssertionError("Expected empty question to be rejected")


def test_tool_retries_transient_failure() -> None:
    attempts = 0

    def flaky_action() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise RuntimeError("temporary failure")
        return "ok"

    assert service.retry_tool(flaky_action) == "ok"
    assert attempts == 3


def test_abstention_detector_recognizes_insufficient_evidence() -> None:
    assert service.signals_abstention("知识库没有明确记录这个结论，证据不足。")
    assert service.signals_abstention("知识库里没有给 RSC 一个完整、独立的定义。")
    assert service.signals_abstention("这个资料我无法据此回答。")
    assert not service.signals_abstention("可以用虚拟滚动。笔记中没有实现细节，具体做法不知道。")
    assert not service.signals_abstention("根据笔记中的说明，可以这样实现。")


def test_agent_refuses_when_model_answers_without_evidence(monkeypatch: Any) -> None:
    class FakeToolCallingModel(GenericFakeChatModel):
        def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
            return self

    monkeypatch.setattr(
        service,
        "ChatOpenAI",
        lambda **kwargs: FakeToolCallingModel(
            messages=iter([AIMessage(content="凭经验可以回答。")])
        ),
    )
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")

    result = service.ask_agent(settings, "没有证据的问题")

    assert result["answer"] == "知识库中没有找到相关证据，暂时无法回答。"
    assert result["citations"] == []


def test_agent_filters_unused_citations_and_remaps_answer(monkeypatch: Any) -> None:
    chunks = [
        RetrievedChunk(1, "JS", "JS.md", "工厂模式", "工厂", 0.1),
        RetrievedChunk(2, "面试", "面试.md", "阿里元境", "工具化", 0.2),
        RetrievedChunk(3, "JS", "JS.md", "装饰器模式", "装饰器", 0.3),
    ]
    monkeypatch.setattr(service, "get_connection", lambda _: nullcontext(object()))
    monkeypatch.setattr(service, "search_chunks", lambda *args, **kwargs: chunks)

    class FakeToolCallingModel(GenericFakeChatModel):
        def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
            return self

    model = FakeToolCallingModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "search_notes",
                            "args": {"query": "设计模式"},
                            "id": "call-search",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(content="装饰器可以增强对象。[3] 工厂用于创建对象。[1]"),
            ]
        )
    )
    monkeypatch.setattr(service, "ChatOpenAI", lambda **kwargs: model)
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")

    result = service.ask_agent(settings, "设计模式")

    assert result["answer"] == "装饰器可以增强对象。[1] 工厂用于创建对象。[2]"
    assert result["citations"] == [chunks[2], chunks[0]]


def test_agent_refuses_uncited_answer_when_evidence_exists(monkeypatch: Any) -> None:
    chunk = RetrievedChunk(1, "JS", "JS.md", "异步", "防抖实现", 0.1)
    monkeypatch.setattr(service, "get_connection", lambda _: nullcontext(object()))
    monkeypatch.setattr(service, "search_chunks", lambda *args, **kwargs: [chunk])

    class FakeToolCallingModel(GenericFakeChatModel):
        def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
            return self

    model = FakeToolCallingModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "search_notes",
                            "args": {"query": "防抖"},
                            "id": "call-search",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(content="防抖可以用定时器实现。"),
            ]
        )
    )
    monkeypatch.setattr(service, "ChatOpenAI", lambda **kwargs: model)
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")

    result = service.ask_agent(settings, "防抖怎么实现？")

    assert "缺少可校验的引用" in result["answer"]
    assert result["citations"] == [chunk]


class RecordingFakeModel(GenericFakeChatModel):
    """按脚本依次返回消息，并记下每次调用实际收到的输入（即裁剪后的版本）。"""

    seen_inputs: list[list[BaseMessage]] = []

    seen_kwargs: list[list[str]] = []

    def bind_tools(self, tools: Any, *, tool_choice: Any = None, **kwargs: Any) -> Any:
        # 和真实模型一样返回一个带 tools 的绑定对象，而不是模型自身
        return self.bind(tools=list(tools))

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: Any = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> Any:
        self.seen_inputs.append(list(messages))
        self.seen_kwargs.append(sorted(kwargs))
        return super()._generate(messages, stop, run_manager, **kwargs)


def search_tool_call(index: int) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "search_notes",
                "args": {"query": f"关键词{index}"},
                "id": f"call-{index}",
                "type": "tool_call",
            }
        ],
    )


def five_chunks(prefix: str) -> list[RetrievedChunk]:
    # 接近真实检索结果：每次 5 条，每条正文约 700 字
    return [
        RetrievedChunk(
            index, f"{prefix}文档{index}", f"{prefix}{index}.md", "小节", "正文内容" * 175, 0.1
        )
        for index in range(5)
    ]


def install_fake_model(monkeypatch: Any, script: list[AIMessage]) -> RecordingFakeModel:
    model = RecordingFakeModel(messages=iter(script))
    monkeypatch.setattr(service, "ChatOpenAI", lambda **kwargs: model)
    return model


def test_history_is_passed_to_the_model_and_not_mistaken_for_the_answer(monkeypatch: Any) -> None:
    chunk = RetrievedChunk(1, "JS", "JS.md", "异步", "防抖实现", 0.1)
    monkeypatch.setattr(service, "get_connection", lambda _: nullcontext(object()))
    monkeypatch.setattr(service, "search_chunks", lambda *args, **kwargs: [chunk])
    model = install_fake_model(
        monkeypatch, [search_tool_call(0), AIMessage(content="本轮回答 [1]")]
    )
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")

    # 历史回答里的 [7] 在本轮没有对应证据：如果把它当成本轮回答，引用校验会不通过
    result = service.ask_agent(
        settings,
        "再详细说说",
        history=[{"question": "防抖怎么实现？", "answer": "历史回答 [7]"}],
    )

    # 工具定义随每次调用一起交给模型；少了它模型就不会调用工具
    assert model.seen_kwargs and all("tools" in keys for keys in model.seen_kwargs)
    # 模型第一次看到的输入：系统提示词、历史问答、当前问题，顺序不变
    first_input = model.seen_inputs[0]
    assert [m.content for m in first_input[1:]] == ["防抖怎么实现？", "历史回答 [7]", "再详细说说"]
    assert result["answer"] == "本轮回答 [1]"  # 不是脚本里排在最后一条 AIMessage 的那条


def test_history_requires_a_question_in_every_turn() -> None:
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")
    try:
        service.ask_agent(settings, "问题", history=[{"question": " ", "answer": "回答"}])
    except ValueError as exc:
        assert str(exc) == "history 中每一轮都必须有 question"
    else:
        raise AssertionError("Expected empty history question to be rejected")


def test_stream_preserves_repeated_identical_chunks() -> None:
    class FakeGraph:
        async def astream_events(self, payload: Any, config: Any, version: str) -> Any:
            for _ in range(2):
                yield {
                    "event": "on_chat_model_stream",
                    "data": {"chunk": AIMessageChunk(content="哈", id="same-id")},
                }

        async def aget_state(self, config: Any) -> Any:
            return SimpleNamespace(
                values={
                    "messages": [
                        HumanMessage(content="测试", id=CURRENT_QUESTION_ID),
                        AIMessage(content="哈哈"),
                    ]
                },
                tasks=[],
            )

    pending = service._PendingRun(
        confirmation_id="stream-test",
        ctx=service._RunContext(),
        graph=FakeGraph(),
        config={},
        settings=Settings(database_url="postgresql://localhost/test"),
        model=BudgetedChatModel(inner=object(), budget=1000, keep_chars=200),
        question="测试",
        history_turns=0,
        created_at=0,
    )

    async def collect_events() -> list[dict[str, Any]]:
        return [event async for event in service._stream_pending(pending, {})]

    events = asyncio.run(collect_events())

    assert [event["delta"] for event in events if event["type"] == "answer_delta"] == [
        "哈",
        "哈",
    ]


def test_usage_is_reported_from_model_metadata(monkeypatch: Any) -> None:
    chunk = RetrievedChunk(1, "JS", "JS.md", "异步", "防抖实现", 0.1)
    monkeypatch.setattr(service, "get_connection", lambda _: nullcontext(object()))
    monkeypatch.setattr(service, "search_chunks", lambda *args, **kwargs: [chunk])

    def with_usage(message: AIMessage, input_tokens: int, cached: int) -> AIMessage:
        message.usage_metadata = {
            "input_tokens": input_tokens,
            "output_tokens": 100,
            "total_tokens": input_tokens + 100,
            "input_token_details": {"cache_read": cached},
        }
        return message

    sink: list[int] = []

    def fake_search(*args: Any, **kwargs: Any) -> list[RetrievedChunk]:
        kwargs["embedding_token_sink"](30)
        sink.append(1)
        return [chunk]

    monkeypatch.setattr(service, "search_chunks", fake_search)
    install_fake_model(
        monkeypatch,
        [
            with_usage(search_tool_call(0), 1000, 0),
            with_usage(AIMessage(content="回答 [1]"), 4000, 2000),
        ],
    )
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")

    result = service.ask_agent(settings, "防抖怎么实现？")

    assert result["usage"] == {
        "input_tokens": 5000,
        "cached_input_tokens": 2000,
        "output_tokens": 200,
        "embedding_tokens": 30,
        "total_tokens": 5230,
    }
    # 3000 × 0.8 + 2000 × 0.1 + 200 × 2.7 + 30 × 0.5，单位：元
    assert result["cost"] == pytest.approx((2400 + 200 + 540 + 15) / 1_000_000)
    assert result["max_input_tokens"] == 4000


def test_long_conversation_stays_within_budget(monkeypatch: Any) -> None:
    """长对话门禁：10 轮长历史 + 7 次检索（每次约 3,700 token），每次模型调用的输入都不超预算。"""
    searches = iter(range(7))
    monkeypatch.setattr(service, "get_connection", lambda _: nullcontext(object()))
    monkeypatch.setattr(
        service, "search_chunks", lambda *args, **kwargs: five_chunks(f"第{next(searches)}次-")
    )
    model = install_fake_model(
        monkeypatch,
        [search_tool_call(index) for index in range(7)] + [AIMessage(content="综合回答 [1] [5]")],
    )
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")
    budget = settings.context_token_budget
    long_history = [
        {
            "question": f"第{index}个问题" + "背景说明" * 50,
            "answer": f"第{index}个回答" + "详细内容" * 300,
        }
        for index in range(10)
    ]

    result = service.ask_agent(settings, "综合以上内容回答", history=long_history)

    estimates = [estimate_messages(messages) for messages in model.seen_inputs]
    assert len(model.seen_inputs) == 8
    assert max(estimates) <= budget
    # 确认这个对话确实长到需要裁剪，而不是本来就没超
    assert result["trimmed_calls"] >= 1
    last_input = model.seen_inputs[-1]
    # 当前问题始终完整保留
    assert any(m.id == "current-question" and m.content == "综合以上内容回答" for m in last_input)
    # 最新一次检索的证据完整，最早一次的证据已被截短，编号不变
    tool_messages = [m for m in last_input if isinstance(m, ToolMessage)]
    assert "正文内容" in str(tool_messages[-1].content) and "已截短" not in str(
        tool_messages[-1].content
    )
    assert "已截短" in str(tool_messages[0].content)
    assert str(tool_messages[0].content).startswith("[1] 来源：")
    # 最终回答只保留实际引用的证据，并按首次出现重编号
    assert result["answer"] == "综合回答 [1] [2]"
    assert len(result["citations"]) == 2


def test_budget_can_be_lowered_by_configuration(monkeypatch: Any) -> None:
    chunk = RetrievedChunk(1, "JS", "JS.md", "异步", "防抖实现", 0.1)
    monkeypatch.setattr(service, "get_connection", lambda _: nullcontext(object()))
    monkeypatch.setattr(service, "search_chunks", lambda *args, **kwargs: [chunk])
    model = install_fake_model(monkeypatch, [search_tool_call(0), AIMessage(content="回答 [1]")])
    settings = Settings(
        database_url="postgresql://localhost/test", chat_api_key="test", context_token_budget=900
    )

    service.ask_agent(settings, "防抖怎么实现？")

    assert all(estimate_messages(messages) <= 900 for messages in model.seen_inputs)
    # 证据很短，截短后内容不变；系统提示词和当前问题原样保留
    assert model.seen_inputs[1][-1].content == "[1] 来源：JS / 异步\n路径：JS.md\n内容：防抖实现"
    assert model.seen_inputs[1][1].content == "防抖怎么实现？"


def test_agent_passes_the_request_timeout_to_the_model_and_the_search(
    monkeypatch: Any,
) -> None:
    seen: dict[str, Any] = {"model_kwargs": None, "search_kwargs": None}
    model = RecordingFakeModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "search_notes",
                            "args": {"query": "防抖"},
                            "id": "call-search",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(content="证据不足，无法回答。"),
            ]
        )
    )

    def fake_openai(**kwargs: Any) -> Any:
        seen["model_kwargs"] = kwargs
        return model

    def fake_search(*args: Any, **kwargs: Any) -> list[RetrievedChunk]:
        seen["search_kwargs"] = kwargs
        return []

    monkeypatch.setattr(service, "ChatOpenAI", fake_openai)
    monkeypatch.setattr(service, "get_connection", lambda _: nullcontext(object()))
    monkeypatch.setattr(service, "search_chunks", fake_search)
    settings = Settings(
        database_url="postgresql://localhost/test", chat_api_key="test", request_timeout_seconds=9
    )

    service.ask_agent(settings, "防抖怎么实现？")

    assert seen["model_kwargs"]["timeout"] == 9
    assert seen["search_kwargs"]["timeout"] == 9


def test_step_limit_run_still_reports_token_usage(monkeypatch: Any) -> None:
    calls_to_limit = service.MAX_AGENT_STEPS + 1
    model = RecordingFakeModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "search_notes",
                            "args": {"query": f"第{index}次检索"},
                            "id": f"call-{index}",
                            "type": "tool_call",
                        }
                    ],
                    usage_metadata={
                        "input_tokens": 100,
                        "output_tokens": 10,
                        "total_tokens": 110,
                        "input_token_details": {"cache_read": 0},
                    },
                )
                for index in range(calls_to_limit)
            ]
        )
    )
    monkeypatch.setattr(service, "ChatOpenAI", lambda **kwargs: model)
    monkeypatch.setattr(service, "get_connection", lambda _: nullcontext(object()))
    monkeypatch.setattr(
        service,
        "search_chunks",
        lambda *args, **kwargs: [RetrievedChunk(1, "JS", "JS.md", "异步", "防抖实现", 0.1)],
    )
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")

    result = service.ask_agent(settings, "防抖怎么实现？")

    # 达到步数上限时图会报错，拿不到消息列表；用量必须在每次调用时就记下来
    assert "步数上限" in result["answer"]
    assert result["usage"]["input_tokens"] == 100 * calls_to_limit
    assert result["usage"]["output_tokens"] == 10 * calls_to_limit
    assert result["max_input_tokens"] == 100
    assert result["cost"] > 0
