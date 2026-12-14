"""Agent 问答 HTTP 接口。"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from knowledge_assistant.ai.agent.service import ask_agent
from knowledge_assistant.api.health import get_settings
from knowledge_assistant.config import Settings

router = APIRouter(tags=["agent"])


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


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


class AskResponse(BaseModel):
    answer: str
    citations: list[Citation]
    tool_calls: list[ToolCall]


@router.post("/api/ask", response_model=AskResponse)
def ask(request: AskRequest, settings: Annotated[Settings, Depends(get_settings)]) -> AskResponse:
    try:
        result = ask_agent(settings, request.question)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Agent 暂时无法完成请求") from exc
    return AskResponse(**result)
