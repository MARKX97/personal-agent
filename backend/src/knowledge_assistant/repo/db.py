"""数据库连接与健康检查。"""

from typing import Any

import psycopg

from knowledge_assistant.domain.health import HealthStatus
from knowledge_assistant.repo.schema import (
    SEARCH_EXTENSION,
    VECTOR_EXTENSION,
    ensure_extensions,
    has_keyword_index,
)

CONNECT_TIMEOUT_SECONDS = 3


def get_connection(database_url: str) -> psycopg.Connection[Any]:
    """建立数据库连接。失败时抛出 psycopg 的异常，由调用方决定如何处理。"""
    return psycopg.connect(database_url, connect_timeout=CONNECT_TIMEOUT_SECONDS)


def check_database(database_url: str) -> HealthStatus:
    """连接数据库并确认 pgvector、pg_search 已启用，BM25 索引已建立。

    任何数据库错误都转换为"不可用"的结果，不向上抛异常，供健康检查接口使用。
    索引未建立不算"不可用"（刚启动、还没入库时本来就没有索引），
    由 `make smoke` 单独检查 keyword_search_enabled。
    """
    connected = False
    try:
        with get_connection(database_url) as conn:
            connected = True
            ensure_extensions(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT extname FROM pg_extension WHERE extname = ANY(%s)",
                    ([VECTOR_EXTENSION, SEARCH_EXTENSION],),
                )
                enabled = {row[0] for row in cur.fetchall()}
            keyword_ready = SEARCH_EXTENSION in enabled and has_keyword_index(conn)
    except psycopg.Error:
        # 连上了但后面的检查出错（例如扩展没有预加载）：如实报告已连接
        return HealthStatus(
            database_connected=connected, pgvector_enabled=False, keyword_search_enabled=False
        )
    return HealthStatus(
        database_connected=True,
        pgvector_enabled=VECTOR_EXTENSION in enabled,
        keyword_search_enabled=keyword_ready,
    )
