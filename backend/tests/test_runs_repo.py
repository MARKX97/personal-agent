"""agent_runs 的汇总范围：按北京时间的自然日，而不是往前推 N×24 小时。"""

from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from knowledge_assistant.repo import runs as runs_repo


class FakeCursor:
    def __init__(self, sql_statements: list[tuple[str, Any]]) -> None:
        self.sql_statements = sql_statements

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(
        self, exc_type: object | None, exc: object | None, traceback: object | None
    ) -> None:
        return None

    def execute(self, sql: str, params: Any = None) -> None:
        self.sql_statements.append((sql, params))

    def fetchall(self) -> list[Any]:
        return []


def test_summarize_runs_filters_by_beijing_calendar_days() -> None:
    statements: list[tuple[str, Any]] = []
    conn = MagicMock()
    conn.cursor.return_value = FakeCursor(statements)
    conn.__enter__.return_value = conn

    with patch("knowledge_assistant.repo.runs.psycopg.connect", return_value=conn):
        runs_repo.summarize_runs("postgresql://localhost/test", 7)

    select = next(sql for sql, _ in statements if "FROM agent_runs" in sql and "::date" in sql)
    params = next(
        params for sql, params in statements if "FROM agent_runs" in sql and "::date" in sql
    )
    select = " ".join(select.split())
    # 起点是北京时间某一天的零点，再往前推 6 天；不是“现在往前推 7×24 小时”
    assert (
        "WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date "
        ">= (now() AT TIME ZONE 'Asia/Shanghai')::date - %s" in select
    )
    assert "now() - make_interval" not in select
    assert params == (6,)
    assert "AT TIME ZONE 'Asia/Shanghai'" in select.split("WHERE")[0]


def test_summarize_runs_rejects_non_positive_days() -> None:
    with pytest.raises(ValueError):
        runs_repo.summarize_runs("postgresql://localhost/test", 0)
