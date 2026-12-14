from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import psycopg
from fastapi.testclient import TestClient

from knowledge_assistant.api.app import create_app
from knowledge_assistant.api.health import get_health_checker
from knowledge_assistant.domain.health import HealthStatus
from knowledge_assistant.repo.db import check_database


@contextmanager
def client_with(status: HealthStatus) -> Iterator[TestClient]:
    """创建"数据库检查结果固定为 status"的测试客户端，不连接真实数据库。"""
    app = create_app()
    # 被覆盖的依赖本身要返回"检查函数"，所以这里返回一个固定返回 status 的函数
    app.dependency_overrides[get_health_checker] = lambda: lambda: status
    with TestClient(app) as client:
        yield client


def test_health_ok() -> None:
    with client_with(
        HealthStatus(database_connected=True, pgvector_enabled=True, keyword_search_enabled=True)
    ) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {
        "status": "ok",
        "database_connected": True,
        "pgvector_enabled": True,
        "keyword_search_enabled": True,
    }


def test_health_unavailable_when_database_down() -> None:
    status = HealthStatus(
        database_connected=False, pgvector_enabled=False, keyword_search_enabled=False
    )
    with client_with(status) as client:
        resp = client.get("/health")
    assert resp.status_code == 503
    assert resp.json() == {
        "status": "unavailable",
        "database_connected": False,
        "pgvector_enabled": False,
        "keyword_search_enabled": False,
    }


def test_health_unavailable_when_pgvector_missing() -> None:
    status = HealthStatus(
        database_connected=True, pgvector_enabled=False, keyword_search_enabled=False
    )
    with client_with(status) as client:
        resp = client.get("/health")
    assert resp.status_code == 503
    assert resp.json()["pgvector_enabled"] is False


def test_check_database_reports_failure_for_unreachable_host() -> None:
    # 端口 1 上没有服务，连接会被拒绝；函数应返回"不可用"而不是抛异常
    status = check_database("postgresql://user:password@127.0.0.1:1/yuque_rag")
    assert status == HealthStatus(
        database_connected=False, pgvector_enabled=False, keyword_search_enabled=False
    )


def test_health_reports_missing_keyword_index_without_becoming_unavailable() -> None:
    # 刚启动、还没入库时没有 BM25 索引：接口仍是 ok，但要如实报告索引未就绪
    status = HealthStatus(
        database_connected=True, pgvector_enabled=True, keyword_search_enabled=False
    )
    with client_with(status) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["keyword_search_enabled"] is False


def test_check_database_reports_connected_when_a_later_check_fails() -> None:
    # 连上了数据库，但启用扩展时报错（例如 pg_search 没有预加载）：应如实报告已连接
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value.__enter__.return_value.execute.side_effect = psycopg.OperationalError(
        "pg_search must be loaded via shared_preload_libraries"
    )
    with patch("knowledge_assistant.repo.db.get_connection", return_value=conn):
        status = check_database("postgresql://user:password@127.0.0.1:1/yuque_rag")
    assert status == HealthStatus(
        database_connected=True, pgvector_enabled=False, keyword_search_enabled=False
    )
    assert status.ok is False
