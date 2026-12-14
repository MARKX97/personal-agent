"""运行记录与成本查询接口。"""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from knowledge_assistant.api.health import get_settings
from knowledge_assistant.config import Settings
from knowledge_assistant.repo.runs import list_runs, summarize_runs

router = APIRouter(tags=["runs"])

MAX_RUNS_LIMIT = 100


class RunRecord(BaseModel):
    run_id: int
    created_at: datetime
    question: str
    history_turns: int
    answer: str
    model: str
    tool_calls: list[dict[str, str]]
    chunk_ids: list[int]
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    embedding_tokens: int
    cost: float
    context_token_budget: int
    max_input_tokens: int
    trimmed_calls: int


class RunSummary(BaseModel):
    days: int
    runs: int
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    embedding_tokens: int
    cost: float
    by_day: list[dict[str, Any]]


def _serialize_run(row: dict[str, Any]) -> RunRecord:
    """把数据库行转成接口模型：时间和费用用标准类型，工具调用保持列表。"""
    return RunRecord(
        run_id=int(row["run_id"]),
        created_at=row["created_at"],
        question=row["question"],
        history_turns=int(row["history_turns"]),
        answer=row["answer"],
        model=row["model"],
        tool_calls=row["tool_calls"],
        chunk_ids=[int(value) for value in row["chunk_ids"]],
        input_tokens=int(row["input_tokens"]),
        cached_input_tokens=int(row["cached_input_tokens"]),
        output_tokens=int(row["output_tokens"]),
        embedding_tokens=int(row["embedding_tokens"]),
        cost=float(row["cost"]),
        context_token_budget=int(row["context_token_budget"]),
        max_input_tokens=int(row["max_input_tokens"]),
        trimmed_calls=int(row["trimmed_calls"]),
    )


@router.get("/api/runs", response_model=list[RunRecord])
def get_runs(
    settings: Annotated[Settings, Depends(get_settings)],
    limit: Annotated[int, Query(ge=1, le=MAX_RUNS_LIMIT)] = 20,
) -> list[RunRecord]:
    try:
        rows = list_runs(settings.database_url, limit)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="运行记录暂时无法查询") from exc
    return [_serialize_run(row) for row in rows]


@router.get("/api/runs/summary", response_model=RunSummary)
def get_run_summary(
    settings: Annotated[Settings, Depends(get_settings)],
    days: Annotated[int, Query(ge=1, le=365)] = 7,
) -> RunSummary:
    try:
        summary = summarize_runs(settings.database_url, days)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="运行记录暂时无法查询") from exc
    return RunSummary(**summary)
