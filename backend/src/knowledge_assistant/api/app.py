"""FastAPI 应用入口。启动命令：uvicorn knowledge_assistant.api.app:app"""

from fastapi import FastAPI

from knowledge_assistant.api.agent import router as agent_router
from knowledge_assistant.api.health import router as health_router
from knowledge_assistant.observability.logging import setup_logging


def create_app() -> FastAPI:
    setup_logging()
    app = FastAPI(title="knowledge_assistant", description="个人知识库 RAG Agent")
    app.include_router(health_router)
    app.include_router(agent_router)
    return app


app = create_app()
