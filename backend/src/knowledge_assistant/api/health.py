"""健康检查接口：确认数据库可用、pgvector 已启用，并报告关键词索引是否就绪。"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from knowledge_assistant.config import Settings
from knowledge_assistant.domain.health import HealthChecker
from knowledge_assistant.repo.db import check_database

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    database_connected: bool
    pgvector_enabled: bool
    keyword_search_enabled: bool


def get_settings() -> Settings:
    return Settings()


def get_health_checker(settings: Annotated[Settings, Depends(get_settings)]) -> HealthChecker:
    return lambda: check_database(settings.database_url)


@router.get("/health", response_model=HealthResponse, responses={503: {"model": HealthResponse}})
def health(
    response: Response,
    checker: Annotated[HealthChecker, Depends(get_health_checker)],
) -> HealthResponse:
    status = checker()
    if not status.ok:
        response.status_code = 503
    return HealthResponse(
        status="ok" if status.ok else "unavailable",
        database_connected=status.database_connected,
        pgvector_enabled=status.pgvector_enabled,
        keyword_search_enabled=status.keyword_search_enabled,
    )
