"""Agent 问答 HTTP 接口。"""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from openai import APITimeoutError
from pydantic import BaseModel, Field

from knowledge_assistant.ai.agent.service import ask_agent
from knowledge_assistant.api.health import get_settings
from knowledge_assistant.config import Settings
from knowledge_assistant.repo.runs import record_run

logger = logging.getLogger(__name__)
router = APIRouter(tags=["agent"])
MAX_HISTORY_TURNS = 50


class Turn(BaseModel):
    """之前的一轮问答。"""

    question: str = Field(min_length=1, max_length=4000)
    answer: str = Field(min_length=1, max_length=16000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    # 之前的对话，最早在前；不传时是单轮问答
    history: list[Turn] = Field(default_factory=list, max_length=MAX_HISTORY_TURNS)


class Citation(BaseModel):
    chunk_id: int
    title: str
    source_path: str
    heading_path: str
    content: str
    distance: float


class ToolCall(BaseModel):
    tool: str
    input: str


class Usage(BaseModel):
    """本次问答的 token 用量（接口返回的真实值）和按单价折算的费用（人民币元）。"""

    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    embedding_tokens: int
    total_tokens: int
    cost: float


class AskResponse(BaseModel):
    answer: str
    citations: list[Citation]
    tool_calls: list[ToolCall]
    # 运行记录写入失败时为 null
    run_id: int | None = None
    usage: Usage
    # 单次模型调用的最大输入 token 数；trimmed_calls 是发生裁剪的模型调用次数
    max_input_tokens: int
    trimmed_calls: int


def _record(
    settings: Settings,
    request: AskRequest,
    result: dict[str, Any],
    citations: list[Citation],
) -> int | None:
    """把本次问答写入 agent_runs。写入失败只记日志，不影响回答。"""
    try:
        return record_run(
            settings.database_url,
            {
                "question": request.question,
                "history_turns": len(request.history),
                "answer": result["answer"],
                "model": settings.chat_model,
                "tool_calls": result["tool_calls"],
                "chunk_ids": [citation.chunk_id for citation in citations],
                "input_tokens": result["usage"]["input_tokens"],
                "cached_input_tokens": result["usage"]["cached_input_tokens"],
                "output_tokens": result["usage"]["output_tokens"],
                "embedding_tokens": result["usage"]["embedding_tokens"],
                "cost": result["cost"],
                "context_token_budget": settings.context_token_budget,
                "max_input_tokens": result["max_input_tokens"],
                "trimmed_calls": result["trimmed_calls"],
            },
        )
    except Exception:
        logger.exception("agent_run_record_failed")
        return None


@router.post("/api/ask", response_model=AskResponse)
def ask(request: AskRequest, settings: Annotated[Settings, Depends(get_settings)]) -> AskResponse:
    try:
        result = ask_agent(
            settings, request.question, [turn.model_dump() for turn in request.history]
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except APITimeoutError as exc:
        raise HTTPException(status_code=504, detail="模型响应超时，请稍后重试") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Agent 暂时无法完成请求") from exc
    citations = [Citation.model_validate(c, from_attributes=True) for c in result["citations"]]
    run_id = _record(settings, request, result, citations)
    return AskResponse(
        answer=result["answer"],
        citations=citations,
        tool_calls=[ToolCall(**call) for call in result["tool_calls"]],
        run_id=run_id,
        usage=Usage(
            cost=result["cost"],
            **result["usage"],
        ),
        max_input_tokens=result["max_input_tokens"],
        trimmed_calls=result["trimmed_calls"],
    )
