"""数据库连接与健康检查。"""

from typing import Any

import psycopg

from knowledge_assistant.domain.health import HealthStatus
from knowledge_assistant.repo.schema import VECTOR_EXTENSION, ensure_extensions

CONNECT_TIMEOUT_SECONDS = 3


def get_connection(database_url: str) -> psycopg.Connection[Any]:
    """建立数据库连接。失败时抛出 psycopg 的异常，由调用方决定如何处理。"""
    return psycopg.connect(database_url, connect_timeout=CONNECT_TIMEOUT_SECONDS)


def check_database(database_url: str) -> HealthStatus:
    """连接数据库并确认 pgvector 已启用。

    任何数据库错误都转换为"不可用"的结果，不向上抛异常，供健康检查接口使用。
    """
    try:
        with get_connection(database_url) as conn:
            ensure_extensions(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM pg_extension WHERE extname = %s",
                    (VECTOR_EXTENSION,),
                )
                enabled = cur.fetchone() is not None
    except psycopg.Error:
        return HealthStatus(database_connected=False, pgvector_enabled=False)
    return HealthStatus(database_connected=True, pgvector_enabled=enabled)
