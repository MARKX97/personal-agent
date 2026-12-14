import importlib.util
from pathlib import Path

import pytest

from knowledge_assistant.domain.health import HealthStatus

SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "check_db.py"
SPEC = importlib.util.spec_from_file_location("check_db", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def _run(
    monkeypatch: pytest.MonkeyPatch, status: HealthStatus, runs_table: bool = True
) -> tuple[int, str]:
    printed: list[str] = []
    monkeypatch.setattr(MODULE, "check_database", lambda _: status)
    monkeypatch.setattr(MODULE, "check_runs_table", lambda _: runs_table)
    monkeypatch.setattr("builtins.print", lambda message: printed.append(message))
    return MODULE.main(), printed[0]


def test_smoke_passes_only_when_keyword_index_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    ready = HealthStatus(
        database_connected=True, pgvector_enabled=True, keyword_search_enabled=True
    )
    assert _run(monkeypatch, ready)[0] == 0


def test_smoke_fails_when_keyword_index_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    status = HealthStatus(
        database_connected=True, pgvector_enabled=True, keyword_search_enabled=False
    )
    code, message = _run(monkeypatch, status)
    assert code == 1
    assert "make ingest" in message


def test_smoke_fails_when_database_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    status = HealthStatus(
        database_connected=False, pgvector_enabled=False, keyword_search_enabled=False
    )
    assert _run(monkeypatch, status)[0] == 1


def test_smoke_fails_when_runs_table_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    status = HealthStatus(
        database_connected=True, pgvector_enabled=True, keyword_search_enabled=True
    )
    code, message = _run(monkeypatch, status, runs_table=False)
    assert code == 1
    assert "agent_runs" in message
