"""数据库表结构与扩展。"""

from typing import Any

import psycopg

VECTOR_EXTENSION = "vector"


def ensure_extensions(conn: psycopg.Connection[Any]) -> None:
    """启用项目所需的扩展。可重复调用：已启用时不会重复创建。"""
    with conn.cursor() as cur:
        cur.execute(f"CREATE EXTENSION IF NOT EXISTS {VECTOR_EXTENSION}")
