"""Agent 问答 HTTP 接口（含 M8 危险操作的人工确认，D-038）。"""

import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from openai import APITimeoutError
from pydantic import BaseModel, Field

from knowledge_assistant.ai.agent.service import (
    ask_agent,
    confirm_agent,
    confirm_agent_stream,
    stream_agent,
)
from knowledge_assistant.ai.retrieval.citations import build_citation_summary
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


class ConfirmRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=64)
    approved: bool


class Citation(BaseModel):
    chunk_id: int
    title: str
    source_path: str
    heading_path: str
    content: str
    summary: str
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


class PendingAction(BaseModel):
    """一个待人工确认的危险操作。"""

    tool: str
    action: str
    filename: str
    preview: str


class Confirmation(BaseModel):
    confirmation_id: str
    actions: list[PendingAction]


class AskResponse(BaseModel):
    # pending_confirmation：危险操作已暂停，等 /api/ask/confirm 确认；此时 answer 为空
    status: Literal["completed", "pending_confirmation"] = "completed"
    confirmation: Confirmation | None = None
    answer: str
    citations: list[Citation]
    tool_calls: list[ToolCall]
    # 运行记录写入失败时为 null；待确认的运行在完成后才写记录
    run_id: int | None = None
    usage: Usage
    # 单次模型调用的最大输入 token 数；trimmed_calls 是发生裁剪的模型调用次数
    max_input_tokens: int
    trimmed_calls: int


def _record(
    settings: Settings,
    result: dict[str, Any],
    citations: list[Citation],
) -> int | None:
    """把本次问答写入 agent_runs。写入失败只记日志，不影响回答。"""
    try:
        return record_run(
            settings.database_url,
            {
                "question": result["question"],
                "history_turns": result["history_turns"],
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


def _build_response(settings: Settings, result: dict[str, Any]) -> AskResponse:
    def citation_value(citation: Any, field: str) -> Any:
        return getattr(citation, field, None) if hasattr(citation, field) else citation[field]

    def canonical_source_path(path: str) -> str:
        normalized = path.replace("\\", "/")
        for marker in ("yuque_docs/", "project_docs/"):
            if marker in normalized:
                return marker + normalized.split(marker, 1)[1]
        return normalized

    citations = [
        Citation(
            chunk_id=citation_value(c, "chunk_id"),
            title=citation_value(c, "title"),
            source_path=canonical_source_path(citation_value(c, "source_path")),
            heading_path=citation_value(c, "heading_path"),
            content=citation_value(c, "content"),
            summary=build_citation_summary(
                citation_value(c, "title"),
                citation_value(c, "heading_path"),
                citation_value(c, "content"),
            ),
            distance=citation_value(c, "distance"),
        )
        for c in result["citations"]
    ]
    pending = result["status"] == "pending_confirmation"
    # 待确认的运行还没有最终回答，完成后（confirm 接口返回时）才写运行记录
    run_id = None if pending else _record(settings, result, citations)
    return AskResponse(
        status=result["status"],
        confirmation=(
            Confirmation(
                confirmation_id=result["confirmation_id"],
                actions=[PendingAction(**action) for action in result["actions"]],
            )
            if pending
            else None
        ),
        answer=result["answer"],
        citations=citations,
        tool_calls=[ToolCall(**call) for call in result["tool_calls"]],
        run_id=run_id,
        usage=Usage(cost=result["cost"], **result["usage"]),
        max_input_tokens=result["max_input_tokens"],
        trimmed_calls=result["trimmed_calls"],
    )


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
    return _build_response(settings, result)


@router.post("/api/ask/confirm", response_model=AskResponse)
def confirm(
    request: ConfirmRequest, settings: Annotated[Settings, Depends(get_settings)]
) -> AskResponse:
    """确认或拒绝待确认的危险操作，恢复运行。同意则执行，拒绝则文件不改动。"""
    try:
        result = confirm_agent(request.confirmation_id, request.approved)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="确认请求不存在或已过期，请重新提问") from exc
    except APITimeoutError as exc:
        raise HTTPException(status_code=504, detail="模型响应超时，请稍后重试") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Agent 暂时无法完成请求") from exc
    return _build_response(settings, result)


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _ask_stream_events(
    settings: Settings,
    request: AskRequest,
) -> AsyncIterator[str]:
    try:
        async for event in stream_agent(
            settings,
            request.question,
            [turn.model_dump() for turn in request.history],
        ):
            event_type = event["type"]
            if event_type in {"done", "pending_confirmation"}:
                response = _build_response(settings, event["result"])
                yield _sse(
                    event_type,
                    {"response": response.model_dump(mode="json")},
                )
            else:
                yield _sse(event_type, event)
    except ValueError as exc:
        yield _sse("error", {"status": 400, "detail": str(exc)})
    except APITimeoutError:
        yield _sse("error", {"status": 504, "detail": "模型响应超时，请稍后重试"})
    except Exception:
        logger.exception("agent_stream_failed")
        yield _sse("error", {"status": 502, "detail": "Agent 暂时无法完成请求"})


async def _confirm_stream_events(
    settings: Settings,
    request: ConfirmRequest,
) -> AsyncIterator[str]:
    try:
        async for event in confirm_agent_stream(request.confirmation_id, request.approved):
            event_type = event["type"]
            if event_type in {"done", "pending_confirmation"}:
                response = _build_response(settings, event["result"])
                yield _sse(event_type, {"response": response.model_dump(mode="json")})
            else:
                yield _sse(event_type, event)
    except KeyError:
        yield _sse(
            "error",
            {"status": 404, "detail": "确认请求不存在或已过期，请重新提问"},
        )
    except APITimeoutError:
        yield _sse("error", {"status": 504, "detail": "模型响应超时，请稍后重试"})
    except Exception:
        logger.exception("agent_confirm_stream_failed")
        yield _sse("error", {"status": 502, "detail": "Agent 暂时无法完成请求"})


@router.post("/api/ask/stream")
async def ask_stream(
    request: AskRequest, settings: Annotated[Settings, Depends(get_settings)]
) -> StreamingResponse:
    return StreamingResponse(
        _ask_stream_events(settings, request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/api/ask/confirm/stream")
async def confirm_stream(
    request: ConfirmRequest, settings: Annotated[Settings, Depends(get_settings)]
) -> StreamingResponse:
    return StreamingResponse(
        _confirm_stream_events(settings, request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
