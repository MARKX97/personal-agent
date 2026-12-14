"""FastAPI 应用入口。启动命令：uvicorn knowledge_assistant.api.app:app"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from knowledge_assistant.api.agent import router as agent_router
from knowledge_assistant.api.health import router as health_router
from knowledge_assistant.api.runs import router as runs_router
from knowledge_assistant.config import Settings
from knowledge_assistant.observability.logging import setup_logging
from knowledge_assistant.repo.db import get_connection
from knowledge_assistant.repo.runs import ensure_runs_table

logger = logging.getLogger(__name__)


@asynccontextmanager
async def prepare_storage(app: FastAPI) -> AsyncIterator[None]:
    """启动时创建 agent_runs 表；数据库不可用时只记警告，由 /health 反映状态。"""
    try:
        with get_connection(Settings().database_url) as conn:
            ensure_runs_table(conn)
    except Exception:
        logger.warning("agent_runs 表未能在启动时创建", exc_info=True)
    yield


def create_app() -> FastAPI:
    setup_logging()
    app = FastAPI(
        title="knowledge_assistant",
        description="个人知识库 RAG Agent",
        lifespan=prepare_storage,
    )
    app.include_router(health_router)
    app.include_router(runs_router)
    app.include_router(agent_router)
    return app


app = create_app()
