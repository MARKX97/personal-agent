"""LangGraph Agent：只读知识库工具 + M8 本地写工具（D-038）。

权限分级：只读和低风险写（新建、追加）直接执行；覆盖、删除在执行前用
LangGraph 的 interrupt 暂停，等人工确认后继续。待确认的运行保存在进程内存里
（应用重启后作废），确认结果记入该次运行的 tool_calls。
"""

import json
import logging
import re
import threading
import time
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Annotated, Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.tools import InjectedToolCallId, tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphRecursionError
from langgraph.prebuilt import create_react_agent
from langgraph.types import Command, interrupt

from knowledge_assistant.ai.agent import local_ops
from knowledge_assistant.ai.agent.budget import BudgetedChatModel
from knowledge_assistant.ai.agent.context import CURRENT_QUESTION_ID, history_to_messages
from knowledge_assistant.ai.retrieval.citations import select_answer_citations
from knowledge_assistant.ai.retrieval.search import RetrievedChunk, search_chunks
from knowledge_assistant.config import Settings
from knowledge_assistant.observability.cost import TokenUsage
from knowledge_assistant.repo.db import get_connection

logger = logging.getLogger(__name__)
MAX_AGENT_STEPS = 8
TOOL_MAX_ATTEMPTS = 3
STEP_LIMIT_MESSAGE = "已达到工具调用步数上限。请根据已有证据回答，证据不足时说明不知道。"
# 待确认运行的有效期和数量上限：防止内存无限增长（D-038）
PENDING_TTL_SECONDS = 3600.0
MAX_PENDING_RUNS = 50
# 确认卡片上的内容预览长度
CONFIRM_PREVIEW_CHARS = 200
ABSTENTION_PATTERNS = (
    r"(?:我|目前|暂时)?(?:不知道|无法回答|无法作答|无法据此回答|不能据此回答)",
    r"(?:知识库|笔记|资料|证据).{0,12}(?:没有|未能|未找到).{0,12}(?:完整|明确|相关|足够|给出|提供|定义|说明|依据)",
    r"(?:无法|不能).{0,10}(?:完整回答|给出|提供|确定|确认|据此回答)",
    r"(?:没有|缺少|缺乏).{0,10}(?:足够|完整|明确|相关).{0,8}(?:信息|证据|定义|说明|依据)",
    r"(?:证据不足|信息不足|资料不足|没有找到相关证据|没有相关证据|没有明确记录)",
)
ABSTENTION_REGEXES = tuple(re.compile(pattern) for pattern in ABSTENTION_PATTERNS)

AGENT_PROMPT = (
    "你是个人知识库助手。优先用工具查证，只能依据工具返回的内容回答。"
    "证据必须直接回答问题；只出现相同关键词、标题或背景提及，不算答案。"
    "笔记里只有相邻概念而没有问题所问的内容时"
    "（例如问原生 CSS 变量，笔记只有 Sass 变量），也不算答案。"
    "回答的详细程度不能超过证据。只有当笔记直接回答了所问的做法或方向、但没有实现步骤时，"
    "才回答方向并引用，同时写明笔记中没有实现步骤。其余证据不足的情况（只有背景、只有相邻概念、"
    "问的是实现步骤而笔记只有方向）都不要补充常识，答案第一句必须明确写‘笔记中没有足够证据，我不知道’，"
    "再简短说明缺少什么。"
    "使用工具返回的编号引用事实结论，例如 [1]。"
    "如果带有之前的对话：历史回答里的引用编号属于当时的检索结果，不能沿用；"
    "本轮的结论只能引用本轮工具返回的编号，需要证据时重新调用工具。"
    "工具返回里标注“内容已截短”的证据只剩开头，需要后面的内容时换个关键词重新检索。"
    "你还有一个本地笔记目录 agent_notes，与只读的知识库分开："
    "list_agent_notes 查看已有笔记；create_note 新建笔记；append_note 向已有笔记追加内容，"
    "这些会直接执行。overwrite_note 覆盖、delete_note 删除已有笔记属于危险操作，"
    "系统会暂停等待用户确认，同意后才执行；调用前先向用户说明将要做什么。"
    "用户拒绝时文件不会改动，必须如实告知，不得声称操作成功。"
    "写操作只针对 agent_notes 内的 .md 文件，文件名用相对路径。"
    "需要保存或整理笔记时，先用检索工具取得证据，再写入；"
    "写入结果（创建、追加、覆盖、删除、被拒绝、失败）必须如实汇报。"
)


def retry_tool[T](action: Callable[[], T]) -> T:
    """Retry transient tool failures up to three total attempts."""
    for attempt in range(1, TOOL_MAX_ATTEMPTS + 1):
        try:
            return action()
        except Exception:
            if attempt == TOOL_MAX_ATTEMPTS:
                raise
            logger.warning("agent_tool_retry", extra={"attempt": attempt})
    raise RuntimeError("unreachable tool retry state")


def signals_abstention(answer: str) -> bool:
    """Recognize an explicit abstention in the answer's opening sentence."""
    opening = re.split(r"(?<=[。！？.!?\n])", answer.lstrip(), maxsplit=1)[0]
    return any(pattern.search(opening) for pattern in ABSTENTION_REGEXES)


class _RunContext:
    """一次问答（含暂停/恢复）共享的状态。

    memoize 按 tool_call_id 缓存工具结果：interrupt 恢复时同一批工具调用会重放，
    已执行过的工具直接返回缓存，避免低风险写被重复执行、证据被重复编号。
    """

    def __init__(self) -> None:
        self.used_chunks: dict[int, RetrievedChunk] = {}
        self.calls: list[dict[str, str]] = []
        self.usage = TokenUsage()
        # 本次问答是否调用过写工具（含被拒绝/失败的）：写结果不要求引用编号
        self.wrote = False
        self._call_index: dict[str, int] = {}
        self._executed: dict[str, str] = {}

    def record_call(self, tool_call_id: str, tool_name: str, tool_input: str) -> None:
        if tool_call_id not in self._call_index:
            self._call_index[tool_call_id] = len(self.calls)
            self.calls.append({"tool": tool_name, "input": tool_input})

    def update_call(self, tool_call_id: str, suffix: str) -> None:
        index = self._call_index.get(tool_call_id)
        if index is not None and not self.calls[index]["input"].endswith(suffix):
            self.calls[index]["input"] += suffix

    def memoize(self, tool_call_id: str, action: Callable[[], str]) -> str:
        if tool_call_id in self._executed:
            return self._executed[tool_call_id]
        result = action()
        self._executed[tool_call_id] = result
        return result


@dataclass
class _PendingRun:
    """一次可暂停/恢复的问答运行。graph 与闭包状态都在进程内存里。"""

    confirmation_id: str
    ctx: _RunContext
    graph: Any
    config: dict[str, Any]
    settings: Settings
    model: BudgetedChatModel
    question: str
    history_turns: int
    created_at: float
    actions: list[dict[str, Any]] = field(default_factory=list)


_pending_lock = threading.Lock()
_pending_runs: dict[str, _PendingRun] = {}


def _purge_expired() -> None:
    """清理过期的待确认运行。调用方必须已持有 _pending_lock。"""
    now = time.monotonic()
    expired = [
        key
        for key, pending in _pending_runs.items()
        if now - pending.created_at > PENDING_TTL_SECONDS
    ]
    for key in expired:
        del _pending_runs[key]


def _register_pending(pending: _PendingRun) -> None:
    with _pending_lock:
        _purge_expired()
        while (
            len(_pending_runs) >= MAX_PENDING_RUNS and pending.confirmation_id not in _pending_runs
        ):
            oldest = min(_pending_runs, key=lambda key: _pending_runs[key].created_at)
            del _pending_runs[oldest]
        _pending_runs[pending.confirmation_id] = pending


def _build_tools(ctx: _RunContext, settings: Settings) -> list[Any]:
    def at_step_limit() -> bool:
        return len(ctx.calls) >= MAX_AGENT_STEPS

    def add_evidence(chunks: list[RetrievedChunk]) -> str:
        evidence: list[str] = []
        index_by_chunk_id = {chunk.chunk_id: index for index, chunk in ctx.used_chunks.items()}
        for chunk in chunks:
            index = index_by_chunk_id.get(chunk.chunk_id)
            if index is None:
                index = len(ctx.used_chunks) + 1
                ctx.used_chunks[index] = chunk
                index_by_chunk_id[chunk.chunk_id] = index
            evidence.append(
                f"[{index}] 来源：{chunk.title} / {chunk.heading_path}\n"
                f"路径：{chunk.source_path}\n内容：{chunk.content}"
            )
        return "\n\n".join(evidence)

    @tool
    def search_notes(
        query: Annotated[str, "要检索的问题或关键词"],
        tool_call_id: Annotated[str, InjectedToolCallId],
    ) -> str:
        """检索知识库相关笔记，返回带编号的证据。回答事实问题时必须优先使用。"""

        def run() -> str:
            if at_step_limit():
                return STEP_LIMIT_MESSAGE
            ctx.record_call(tool_call_id, "search_notes", query)

            def search() -> list[RetrievedChunk]:
                with get_connection(settings.database_url) as conn:
                    return search_chunks(
                        conn,
                        query,
                        settings.embedding_api_key,
                        settings.embedding_base_url,
                        settings.embedding_model,
                        settings.embedding_dimensions,
                        settings.retrieval_top_k,
                        settings.retrieval_candidate_pool,
                        settings.rrf_k,
                        embedding_token_sink=ctx.usage.add_embedding_tokens,
                        timeout=settings.request_timeout_seconds,
                    )

            chunks = retry_tool(search)
            return add_evidence(chunks) if chunks else "没有找到相关证据。"

        return ctx.memoize(tool_call_id, run)

    @tool
    def list_notes(tool_call_id: Annotated[str, InjectedToolCallId]) -> str:
        """列出知识库中的文档标题和来源路径。"""

        def run() -> str:
            if at_step_limit():
                return STEP_LIMIT_MESSAGE
            ctx.record_call(tool_call_id, "list_notes", "")

            def list_documents() -> list[tuple[str, str]]:
                with get_connection(settings.database_url) as conn, conn.cursor() as cur:
                    cur.execute("SELECT title, source_path FROM documents ORDER BY title")
                    return cur.fetchall()

            rows = retry_tool(list_documents)
            return "\n".join(f"{title} — {path}" for title, path in rows) or "知识库为空。"

        return ctx.memoize(tool_call_id, run)

    @tool
    def read_section(
        title: Annotated[str, "文档标题"],
        heading: Annotated[str, "标题路径或标题关键词"],
        tool_call_id: Annotated[str, InjectedToolCallId],
    ) -> str:
        """读取指定文档中匹配标题的段落。"""

        def run() -> str:
            if at_step_limit():
                return STEP_LIMIT_MESSAGE
            ctx.record_call(tool_call_id, "read_section", f"{title}: {heading}")

            def read_chunks() -> list[tuple[int, str, str, str, str]]:
                with get_connection(settings.database_url) as conn, conn.cursor() as cur:
                    cur.execute(
                        "SELECT c.chunk_id, d.title, d.source_path, c.heading_path, c.content "
                        "FROM chunks c JOIN documents d ON d.doc_id=c.doc_id "
                        "WHERE d.title ILIKE %s AND c.heading_path ILIKE %s "
                        "ORDER BY c.chunk_index LIMIT 5",
                        (f"%{title}%", f"%{heading}%"),
                    )
                    return cur.fetchall()

            rows = retry_tool(read_chunks)
            chunks = [RetrievedChunk(row[0], row[1], row[2], row[3], row[4], 0.0) for row in rows]
            return add_evidence(chunks) if chunks else "没有找到该段落。"

        return ctx.memoize(tool_call_id, run)

    @tool
    def list_agent_notes(tool_call_id: Annotated[str, InjectedToolCallId]) -> str:
        """列出 Agent 笔记目录（agent_notes）中已有笔记的相对路径和大小。"""

        def run() -> str:
            if at_step_limit():
                return STEP_LIMIT_MESSAGE
            ctx.record_call(tool_call_id, "list_agent_notes", "")
            try:
                root = local_ops.resolve_notes_root(settings.agent_notes_dir)
                rows = local_ops.list_notes(root)
            except (ValueError, OSError) as exc:
                return f"读取失败：{exc}"
            return (
                "\n".join(f"{name} — {size} 字节" for name, size in rows)
                or "笔记目录为空，可用 create_note 新建。"
            )

        return ctx.memoize(tool_call_id, run)

    def low_risk_write(
        tool_call_id: str, tool_name: str, tool_input: str, action: Callable[[Any], str]
    ) -> str:
        """低风险写（新建、追加）：直接执行；路径与内容校验失败时把原因交回模型。"""

        def run() -> str:
            if at_step_limit():
                return STEP_LIMIT_MESSAGE
            ctx.record_call(tool_call_id, tool_name, tool_input)
            ctx.wrote = True
            try:
                root = local_ops.resolve_notes_root(settings.agent_notes_dir)
                return action(root)
            except (ValueError, OSError) as exc:
                return f"操作未执行：{exc}"

        return ctx.memoize(tool_call_id, run)

    @tool
    def create_note(
        filename: Annotated[str, "agent_notes 目录内的相对路径，.md 结尾"],
        content: Annotated[str, "笔记的完整内容"],
        tool_call_id: Annotated[str, InjectedToolCallId],
    ) -> str:
        """在 Agent 笔记目录新建笔记（低风险写，直接执行）。文件已存在时报错，不会覆盖。"""
        return low_risk_write(
            tool_call_id,
            "create_note",
            f"{filename}（{len(content)} 字符）",
            lambda root: (
                f"已创建 {local_ops.create_note(root, filename, content).relative_to(root)}。"
            ),
        )

    @tool
    def append_note(
        filename: Annotated[str, "agent_notes 目录内已有笔记的相对路径"],
        content: Annotated[str, "要追加到笔记末尾的内容"],
        tool_call_id: Annotated[str, InjectedToolCallId],
    ) -> str:
        """向 Agent 笔记目录中的已有笔记追加内容（低风险写，直接执行）。文件不存在时报错。"""

        def perform(root: Any) -> str:
            target = local_ops.append_note(root, filename, content)
            return f"已向 {target.relative_to(root)} 追加内容。"

        return low_risk_write(
            tool_call_id,
            "append_note",
            f"{filename}（追加 {len(content)} 字符）",
            perform,
        )

    def dangerous_write(
        tool_call_id: str,
        tool_name: str,
        tool_input: str,
        action_label: str,
        filename: str,
        preview: Callable[[Any], str],
        action: Callable[[Any], str],
    ) -> str:
        """危险操作（覆盖、删除）：先校验路径，再用 interrupt 暂停等人工确认。

        interrupt 之前的代码在恢复时会重放，所以这里只做只读校验；
        真正的写操作发生在拿到确认之后，且整个工具按 tool_call_id 缓存结果。
        """

        def run() -> str:
            if at_step_limit():
                return STEP_LIMIT_MESSAGE
            ctx.record_call(tool_call_id, tool_name, tool_input)
            ctx.wrote = True
            try:
                root = local_ops.resolve_notes_root(settings.agent_notes_dir)
                target = local_ops.validate_note_path(root, filename)
                if not target.exists():
                    return f"操作未执行：{filename} 不存在。"
                preview_text = preview(root)
            except (ValueError, OSError) as exc:
                return f"操作未执行：{exc}"
            decision = interrupt(
                {
                    "tool": tool_name,
                    "action": action_label,
                    "filename": str(target.relative_to(root)),
                    "preview": preview_text,
                }
            )
            approved = isinstance(decision, dict) and bool(decision.get("approved"))
            ctx.update_call(
                tool_call_id, "（人工确认：同意）" if approved else "（人工确认：拒绝）"
            )
            if not approved:
                return f"用户拒绝了本次{action_label}操作，文件未改动。"
            try:
                return action(root)
            except (ValueError, OSError) as exc:
                return f"用户已同意，但操作失败：{exc}"

        return ctx.memoize(tool_call_id, run)

    @tool
    def overwrite_note(
        filename: Annotated[str, "agent_notes 目录内已有笔记的相对路径"],
        content: Annotated[str, "覆盖后的完整内容"],
        tool_call_id: Annotated[str, InjectedToolCallId],
    ) -> str:
        """覆盖 Agent 笔记目录中的已有笔记。危险操作：系统会暂停等待用户确认，同意后才执行。"""

        def preview(root: Any) -> str:
            local_ops.validate_content(content)
            return content[:CONFIRM_PREVIEW_CHARS]

        def perform(root: Any) -> str:
            target = local_ops.overwrite_note(root, filename, content)
            return f"用户已同意，已覆盖 {target.relative_to(root)}。"

        return dangerous_write(
            tool_call_id,
            "overwrite_note",
            f"{filename}（{len(content)} 字符）",
            "覆盖",
            filename,
            preview,
            perform,
        )

    @tool
    def delete_note(
        filename: Annotated[str, "agent_notes 目录内要删除的笔记相对路径"],
        tool_call_id: Annotated[str, InjectedToolCallId],
    ) -> str:
        """删除 Agent 笔记目录中的已有笔记。危险操作：系统会暂停等待用户确认，同意后才执行。"""

        def preview(root: Any) -> str:
            target = local_ops.validate_note_path(root, filename)
            return target.read_text(encoding="utf-8")[:CONFIRM_PREVIEW_CHARS]

        def perform(root: Any) -> str:
            local_ops.delete_note(root, filename)
            return f"用户已同意，已删除 {filename}。"

        return dangerous_write(
            tool_call_id,
            "delete_note",
            filename,
            "删除",
            filename,
            preview,
            perform,
        )

    return [
        search_notes,
        list_notes,
        read_section,
        list_agent_notes,
        create_note,
        append_note,
        overwrite_note,
        delete_note,
    ]


def _create_pending(
    settings: Settings, question: str, history: list[dict[str, str]] | None = None
) -> tuple[_PendingRun, list[BaseMessage]]:
    """创建一次可暂停恢复的 Agent 运行，供整包和流式接口共用。"""
    if not question.strip():
        raise ValueError("问题不能为空")
    if not settings.chat_api_key:
        raise ValueError("缺少 CHAT_API_KEY，请在 backend/.env 配置")
    turns = history or []
    if any(not str(turn.get("question", "")).strip() for turn in turns):
        raise ValueError("history 中每一轮都必须有 question")
    ctx = _RunContext()
    model = BudgetedChatModel(
        inner=ChatOpenAI(
            model=settings.chat_model,
            api_key=settings.chat_api_key,
            base_url=settings.chat_base_url,
            temperature=0,
            max_retries=2,
            timeout=settings.request_timeout_seconds,
        ),
        budget=settings.context_token_budget,
        keep_chars=settings.evidence_keep_chars,
        history_count=2 * len(turns),
        # 用量在每次调用时就累计：达到步数上限时图会报错，拿不到消息列表
        on_model_call=ctx.usage.add_model_call,
    )
    graph = create_react_agent(
        model, _build_tools(ctx, settings), prompt=AGENT_PROMPT, checkpointer=InMemorySaver()
    )
    confirmation_id = uuid.uuid4().hex
    pending = _PendingRun(
        confirmation_id=confirmation_id,
        ctx=ctx,
        graph=graph,
        config={
            "recursion_limit": MAX_AGENT_STEPS * 2 + 1,
            "configurable": {"thread_id": confirmation_id},
        },
        settings=settings,
        model=model,
        question=question,
        history_turns=len(turns),
        created_at=time.monotonic(),
    )
    input_messages = history_to_messages(turns) + [HumanMessage(question, id=CURRENT_QUESTION_ID)]
    return pending, input_messages


def ask_agent(
    settings: Settings, question: str, history: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    """运行 ReAct Agent，返回答案、引用、工具运行记录和 token 用量。

    history 是之前轮次的问答（每项含 question 和 answer），最早在前；不传时是单轮问答。
    每次调用模型前都会把输入裁剪到 settings.context_token_budget 以内
    （规则见 context.fit_to_budget）。

    模型调用危险写工具（覆盖、删除）时返回 status=pending_confirmation 和
    confirmation_id，用 confirm_agent 恢复（D-038）。
    """
    pending, input_messages = _create_pending(settings, question, history)
    return _advance(pending, {"messages": input_messages})


def confirm_agent(confirmation_id: str, approved: bool) -> dict[str, Any]:
    """确认或拒绝一次待确认的危险操作，恢复运行并返回与 ask_agent 相同结构的结果。

    待确认运行不存在或已过期（应用重启、超过有效期、被数量上限挤出）时抛 KeyError。
    """
    with _pending_lock:
        _purge_expired()
        # 原子取走待确认请求：恢复期间第二个请求以相同 confirmation_id 到达时会得到 404，
        # 避免同一图被并发恢复两次。
        pending = _pending_runs.pop(confirmation_id, None)
    if pending is None:
        raise KeyError("确认请求不存在或已过期，请重新提问")
    return _advance(pending, Command(resume={"approved": approved}))


async def stream_agent(
    settings: Settings, question: str, history: list[dict[str, str]] | None = None
) -> AsyncIterator[dict[str, Any]]:
    """流式运行 Agent；整包接口和流式接口共用同一份运行状态与最终化逻辑。"""
    pending, input_messages = _create_pending(settings, question, history)
    async for event in _stream_pending(pending, {"messages": input_messages}):
        yield event


async def confirm_agent_stream(
    confirmation_id: str, approved: bool
) -> AsyncIterator[dict[str, Any]]:
    """流式恢复一次待确认的危险操作。"""
    with _pending_lock:
        _purge_expired()
        pending = _pending_runs.pop(confirmation_id, None)
    if pending is None:
        raise KeyError("确认请求不存在或已过期，请重新提问")
    async for event in _stream_pending(pending, Command(resume={"approved": approved})):
        yield event


async def _stream_pending(pending: _PendingRun, payload: Any) -> AsyncIterator[dict[str, Any]]:
    interrupt_values: list[Any] = []
    try:
        async for event in pending.graph.astream_events(payload, pending.config, version="v2"):
            event_name = event.get("event")
            data = event.get("data") or {}
            if event_name == "on_chat_model_stream":
                chunk = data.get("chunk")
                content = getattr(chunk, "content", "")
                if isinstance(content, str) and content:
                    yield {"type": "answer_delta", "delta": content}
            elif event_name == "on_tool_start":
                tool_name = str(event.get("name") or "")
                tool_input = data.get("input")
                yield {
                    "type": "tool",
                    "tool": tool_name,
                    "input": json.dumps(tool_input, ensure_ascii=False)
                    if tool_input is not None
                    else "",
                }
            elif event_name == "on_chain_end":
                output = data.get("output")
                if isinstance(output, dict) and "__interrupt__" in output:
                    interrupt_values = list(output["__interrupt__"])
    except GraphRecursionError:
        with _pending_lock:
            _pending_runs.pop(pending.confirmation_id, None)
        answer = "达到工具调用步数上限，证据不足，我不知道如何可靠回答。"
        if pending.ctx.used_chunks:
            answer += " [1]"
        yield {"type": "done", "result": _finalize(pending, answer)}
        return

    state = await pending.graph.aget_state(pending.config)
    state_values = dict(getattr(state, "values", {}) or {})
    if not interrupt_values:
        tasks = getattr(state, "tasks", []) or []
        for task in tasks:
            for item in getattr(task, "interrupts", []) or []:
                interrupt_values.append(item)

    if interrupt_values:
        pending.actions = [
            dict(item.value if hasattr(item, "value") else item) for item in interrupt_values
        ]
        _register_pending(pending)
        result = {
            "status": "pending_confirmation",
            "confirmation_id": pending.confirmation_id,
            "actions": pending.actions,
            "question": pending.question,
            "history_turns": pending.history_turns,
            "answer": "",
            "citations": [],
            "tool_calls": [dict(call) for call in pending.ctx.calls[:MAX_AGENT_STEPS]],
            "usage": pending.ctx.usage.as_dict(),
            "cost": pending.ctx.usage.cost(pending.settings),
            "max_input_tokens": pending.ctx.usage.max_input_tokens,
            "trimmed_calls": pending.model.trimmed_calls,
        }
        yield {"type": "pending_confirmation", "result": result}
        return

    with _pending_lock:
        _pending_runs.pop(pending.confirmation_id, None)
    messages: list[BaseMessage] = state_values.get("messages", [])
    answer = "无法生成回答。"
    try:
        question_position = next(
            i for i, message in enumerate(messages) if message.id == CURRENT_QUESTION_ID
        )
        new_messages = messages[question_position + 1 :]
        answer = str(
            next(
                (
                    message.content
                    for message in reversed(new_messages)
                    if isinstance(message, AIMessage) and not message.tool_calls
                ),
                "无法生成回答。",
            )
        )
    except (StopIteration, AttributeError):
        pass
    yield {"type": "done", "result": _finalize(pending, answer)}


def _advance(pending: _PendingRun, payload: Any) -> dict[str, Any]:
    """推进一次运行：正常结束则整理结果；遇到 interrupt 则登记待确认并返回。"""
    ctx = pending.ctx
    settings = pending.settings
    try:
        result = pending.graph.invoke(payload, pending.config)
    except GraphRecursionError:
        with _pending_lock:
            _pending_runs.pop(pending.confirmation_id, None)
        answer = "达到工具调用步数上限，证据不足，我不知道如何可靠回答。"
        if ctx.used_chunks:
            answer += " [1]"
        return _finalize(pending, answer)
    interrupts = result.get("__interrupt__") or []
    if interrupts:
        pending.actions = [dict(item.value) for item in interrupts]
        _register_pending(pending)
        return {
            "status": "pending_confirmation",
            "confirmation_id": pending.confirmation_id,
            "actions": pending.actions,
            "question": pending.question,
            "history_turns": pending.history_turns,
            "answer": "",
            "citations": [],
            "tool_calls": [dict(call) for call in ctx.calls[:MAX_AGENT_STEPS]],
            "usage": ctx.usage.as_dict(),
            "cost": ctx.usage.cost(settings),
            "max_input_tokens": ctx.usage.max_input_tokens,
            "trimmed_calls": pending.model.trimmed_calls,
        }
    with _pending_lock:
        _pending_runs.pop(pending.confirmation_id, None)
    messages: list[BaseMessage] = result["messages"]
    # 只看当前问题之后新产生的消息，不把传入的历史问答算进来
    question_position = next(i for i, m in enumerate(messages) if m.id == CURRENT_QUESTION_ID)
    new_messages = messages[question_position + 1 :]
    answer = str(
        next(
            (
                m.content
                for m in reversed(new_messages)
                if isinstance(m, AIMessage) and not m.tool_calls
            ),
            "无法生成回答。",
        )
    )
    return _finalize(pending, str(answer))


def _finalize(pending: _PendingRun, answer: str) -> dict[str, Any]:
    ctx = pending.ctx
    settings = pending.settings
    # 写操作的结果（创建/追加/被拒绝等）不要求引用编号；纯问答仍按原规则校验
    if not ctx.wrote:
        if ctx.used_chunks:
            try:
                answer, cited_chunks = select_answer_citations(
                    answer, list(ctx.used_chunks.values())
                )
                ctx.used_chunks = {
                    index: chunk for index, chunk in enumerate(cited_chunks, start=1)
                }
            except ValueError:
                answer = (
                    "检索到相关资料，但回答缺少可校验的引用；为避免误导，我不知道如何可靠作答。"
                )
        elif "不知道" not in answer and "没有找到" not in answer:
            answer = "知识库中没有找到相关证据，暂时无法回答。"
    calls = ctx.calls[:MAX_AGENT_STEPS]
    logger.info(
        "agent_run",
        extra={
            "tool_calls": calls,
            "chunk_ids": [c.chunk_id for c in ctx.used_chunks.values()],
            "answer": answer,
            **ctx.usage.as_dict(),
        },
    )
    return {
        "status": "completed",
        "answer": answer,
        "citations": list(ctx.used_chunks.values()),
        "tool_calls": calls,
        "usage": ctx.usage.as_dict(),
        "cost": ctx.usage.cost(settings),
        "max_input_tokens": ctx.usage.max_input_tokens,
        "trimmed_calls": pending.model.trimmed_calls,
        "question": pending.question,
        "history_turns": pending.history_turns,
    }
