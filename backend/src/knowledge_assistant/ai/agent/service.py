"""LangGraph Agent 及其只读知识库工具。"""

import logging
import re
from collections.abc import Callable
from typing import Annotated, Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.errors import GraphRecursionError
from langgraph.prebuilt import create_react_agent

from knowledge_assistant.ai.agent.budget import BudgetedChatModel
from knowledge_assistant.ai.agent.context import CURRENT_QUESTION_ID, history_to_messages
from knowledge_assistant.ai.retrieval.citations import validate_citations
from knowledge_assistant.ai.retrieval.search import RetrievedChunk, search_chunks
from knowledge_assistant.config import Settings
from knowledge_assistant.observability.cost import TokenUsage
from knowledge_assistant.repo.db import get_connection

logger = logging.getLogger(__name__)
MAX_AGENT_STEPS = 8
TOOL_MAX_ATTEMPTS = 3
ABSTENTION_PATTERNS = (
    r"(?:我|目前|暂时)?(?:不知道|无法回答|无法作答|无法据此回答|不能据此回答)",
    r"(?:知识库|笔记|资料|证据).{0,12}(?:没有|未能|未找到).{0,12}(?:完整|明确|相关|足够|给出|提供|定义|说明|依据)",
    r"(?:无法|不能).{0,10}(?:完整回答|给出|提供|确定|确认|据此回答)",
    r"(?:没有|缺少|缺乏).{0,10}(?:足够|完整|明确|相关).{0,8}(?:信息|证据|定义|说明|依据)",
    r"(?:证据不足|信息不足|资料不足|没有找到相关证据|没有相关证据|没有明确记录)",
)
ABSTENTION_REGEXES = tuple(re.compile(pattern) for pattern in ABSTENTION_PATTERNS)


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


def ask_agent(
    settings: Settings, question: str, history: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    """运行只读 ReAct Agent，返回答案、引用、工具运行记录和 token 用量。

    history 是之前轮次的问答（每项含 question 和 answer），最早在前；不传时是单轮问答。
    每次调用模型前都会把输入裁剪到 settings.context_token_budget 以内
    （规则见 context.fit_to_budget）。
    """
    if not question.strip():
        raise ValueError("问题不能为空")
    if not settings.chat_api_key:
        raise ValueError("缺少 CHAT_API_KEY，请在 backend/.env 配置")
    turns = history or []
    if any(not str(turn.get("question", "")).strip() for turn in turns):
        raise ValueError("history 中每一轮都必须有 question")
    used_chunks: dict[int, RetrievedChunk] = {}
    calls: list[dict[str, str]] = []
    usage = TokenUsage()

    def at_step_limit() -> bool:
        return len(calls) >= MAX_AGENT_STEPS

    def add_evidence(chunks: list[RetrievedChunk]) -> str:
        evidence: list[str] = []
        for chunk in chunks:
            index = len(used_chunks) + 1
            used_chunks[index] = chunk
            evidence.append(
                f"[{index}] 来源：{chunk.title} / {chunk.heading_path}\n"
                f"路径：{chunk.source_path}\n内容：{chunk.content}"
            )
        return "\n\n".join(evidence)

    @tool
    def search_notes(query: Annotated[str, "要检索的问题或关键词"]) -> str:
        """检索知识库相关笔记，返回带编号的证据。回答事实问题时必须优先使用。"""
        if at_step_limit():
            return "已达到工具调用步数上限。请根据已有证据回答，证据不足时说明不知道。"
        calls.append({"tool": "search_notes", "input": query})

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
                    embedding_token_sink=usage.add_embedding_tokens,
                    timeout=settings.request_timeout_seconds,
                )

        chunks = retry_tool(search)
        return add_evidence(chunks) if chunks else "没有找到相关证据。"

    @tool
    def list_notes() -> str:
        """列出知识库中的文档标题和来源路径。"""
        if at_step_limit():
            return "已达到工具调用步数上限。请根据已有证据回答，证据不足时说明不知道。"
        calls.append({"tool": "list_notes", "input": ""})

        def list_documents() -> list[tuple[str, str]]:
            with get_connection(settings.database_url) as conn, conn.cursor() as cur:
                cur.execute("SELECT title, source_path FROM documents ORDER BY title")
                return cur.fetchall()

        rows = retry_tool(list_documents)
        return "\n".join(f"{title} — {path}" for title, path in rows) or "知识库为空。"

    @tool
    def read_section(
        title: Annotated[str, "文档标题"], heading: Annotated[str, "标题路径或标题关键词"]
    ) -> str:
        """读取指定文档中匹配标题的段落。"""
        if at_step_limit():
            return "已达到工具调用步数上限。请根据已有证据回答，证据不足时说明不知道。"
        calls.append({"tool": "read_section", "input": f"{title}: {heading}"})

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
        on_model_call=usage.add_model_call,
    )
    graph = create_react_agent(
        model,
        [search_notes, list_notes, read_section],
        prompt="你是个人知识库助手。优先用工具查证，只能依据工具返回的内容回答。"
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
        "工具返回里标注“内容已截短”的证据只剩开头，需要后面的内容时换个关键词重新检索。",
    )
    input_messages: list[BaseMessage] = history_to_messages(turns) + [
        HumanMessage(question, id=CURRENT_QUESTION_ID)
    ]
    new_messages: list[BaseMessage] = []
    try:
        result = graph.invoke(
            {"messages": input_messages}, config={"recursion_limit": MAX_AGENT_STEPS * 2 + 1}
        )
        messages: list[BaseMessage] = result["messages"]
        # 只看当前问题之后新产生的消息，不把传入的历史问答算进来
        question_position = next(i for i, m in enumerate(messages) if m.id == CURRENT_QUESTION_ID)
        new_messages = messages[question_position + 1 :]
        answer = next(
            (
                m.content
                for m in reversed(new_messages)
                if isinstance(m, AIMessage) and not m.tool_calls
            ),
            "无法生成回答。",
        )
    except GraphRecursionError:
        answer = "达到工具调用步数上限，证据不足，我不知道如何可靠回答。"
        if used_chunks:
            answer += " [1]"
    if used_chunks:
        try:
            validate_citations(str(answer), len(used_chunks))
        except ValueError:
            answer = "检索到相关资料，但回答缺少可校验的引用；为避免误导，我不知道如何可靠作答。"
    elif "不知道" not in str(answer) and "没有找到" not in str(answer):
        answer = "知识库中没有找到相关证据，暂时无法回答。"
    calls = calls[:MAX_AGENT_STEPS]
    logger.info(
        "agent_run",
        extra={
            "tool_calls": calls,
            "chunk_ids": [c.chunk_id for c in used_chunks.values()],
            "answer": answer,
            **usage.as_dict(),
        },
    )
    return {
        "answer": str(answer),
        "citations": list(used_chunks.values()),
        "tool_calls": calls,
        "usage": usage.as_dict(),
        "cost": usage.cost(settings),
        "max_input_tokens": usage.max_input_tokens,
        "trimmed_calls": model.trimmed_calls,
    }
