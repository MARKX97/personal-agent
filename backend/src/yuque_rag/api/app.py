"""FastAPI 应用入口。启动命令：uvicorn yuque_rag.api.app:app"""

from fastapi import FastAPI

from yuque_rag.api.health import router as health_router
from yuque_rag.observability.logging import setup_logging


def create_app() -> FastAPI:
    setup_logging()
    app = FastAPI(title="yuque_rag", description="个人语雀知识库 RAG Agent")
    app.include_router(health_router)
    return app


app = create_app()
