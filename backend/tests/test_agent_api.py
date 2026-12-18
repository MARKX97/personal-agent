from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, cast

import httpx
from fastapi.testclient import TestClient
from openai import APITimeoutError

from knowledge_assistant.api import agent as agent_api
from knowledge_assistant.api import runs as runs_api
from knowledge_assistant.api.app import create_app
from knowledge_assistant.api.health import get_settings
from knowledge_assistant.config import Settings


def fake_result(question: str, history_turns: int = 0) -> dict[str, Any]:
    return {
        "status": "completed",
        "question": question,
        "history_turns": history_turns,
        "answer": "回答 [1]",
        "citations": [
            {
                "chunk_id": 1,
                "title": "JS",
                "source_path": "JS.md",
                "heading_path": "异步",
                "content": "正文",
                "distance": 0.1,
            }
        ],
        "tool_calls": [{"tool": "search_notes", "input": question}],
        "usage": {
            "input_tokens": 5000,
            "cached_input_tokens": 2000,
            "output_tokens": 200,
            "embedding_tokens": 30,
            "total_tokens": 5230,
        },
        "cost": 0.000955,
        "max_input_tokens": 4000,
        "trimmed_calls": 1,
    }


def client_with(settings: Settings) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def test_ask_endpoint_returns_answer_usage_and_run_id(monkeypatch: Any) -> None:
    settings = Settings(database_url="postgresql://localhost/test")
    seen: list[tuple[str, list[dict[str, str]]]] = []

    def fake_ask_agent(
        settings: Settings, question: str, history: list[dict[str, str]] | None = None
    ) -> dict[str, Any]:
        seen.append((question, history or []))
        return fake_result(question, len(history or []))

    monkeypatch.setattr(agent_api, "ask_agent", fake_ask_agent)
    recorded: list[tuple[str, dict[str, Any]]] = []

    def fake_record_run(url: str, record: dict[str, Any]) -> int:
        recorded.append((url, record))
        return 7

    monkeypatch.setattr(agent_api, "record_run", fake_record_run)

    with client_with(settings) as client:
        response = client.post(
            "/api/ask",
            json={
                "question": "再详细说说",
                "history": [{"question": "防抖怎么实现？", "answer": "之前的回答 [1]"}],
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "回答 [1]"
    assert body["citations"][0]["chunk_id"] == 1
    assert body["tool_calls"] == [{"tool": "search_notes", "input": "再详细说说"}]
    assert body["run_id"] == 7
    assert body["usage"] == {
        "input_tokens": 5000,
        "cached_input_tokens": 2000,
        "output_tokens": 200,
        "embedding_tokens": 30,
        "total_tokens": 5230,
        "cost": 0.000955,
    }
    assert body["max_input_tokens"] == 4000
    assert body["trimmed_calls"] == 1
    # 历史问答原样交给 Agent
    assert seen == [("再详细说说", [{"question": "防抖怎么实现？", "answer": "之前的回答 [1]"}])]
    # 运行记录包含用量、费用和预算
    url, record = recorded[0]
    assert url == settings.database_url
    assert record["history_turns"] == 1
    assert record["input_tokens"] == 5000
    assert record["cost"] == 0.000955
    assert record["context_token_budget"] == 16000


def test_stream_endpoint_emits_delta_and_done(monkeypatch: Any) -> None:
    settings = Settings(database_url="postgresql://localhost/test")

    async def fake_stream(
        settings: Settings,
        question: str,
        history: list[dict[str, str]] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        yield {"type": "answer_delta", "delta": "回答"}
        yield {"type": "done", "result": fake_result(question)}

    monkeypatch.setattr(agent_api, "stream_agent", fake_stream)
    monkeypatch.setattr(agent_api, "record_run", lambda url, record: 8)

    with client_with(settings) as client:
        response = client.post("/api/ask/stream", json={"question": "问题"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "event: answer_delta" in response.text
    assert '"delta": "回答"' in response.text
    assert "event: done" in response.text
    assert '"answer": "回答 [1]"' in response.text


def test_confirm_stream_endpoint_emits_done(monkeypatch: Any) -> None:
    settings = Settings(database_url="postgresql://localhost/test")

    async def fake_confirm_stream(
        confirmation_id: str,
        approved: bool,
    ) -> AsyncIterator[dict[str, Any]]:
        yield {"type": "done", "result": fake_result("覆盖笔记")}

    monkeypatch.setattr(agent_api, "confirm_agent_stream", fake_confirm_stream)
    monkeypatch.setattr(agent_api, "record_run", lambda url, record: 9)

    with client_with(settings) as client:
        response = client.post(
            "/api/ask/confirm/stream",
            json={"confirmation_id": "abc123", "approved": True},
        )

    assert response.status_code == 200
    assert "event: done" in response.text
    assert '"answer": "回答 [1]"' in response.text


def test_ask_endpoint_works_without_history(monkeypatch: Any) -> None:
    settings = Settings(database_url="postgresql://localhost/test")
    monkeypatch.setattr(
        agent_api, "ask_agent", lambda settings, question, history=None: fake_result(question)
    )
    monkeypatch.setattr(agent_api, "record_run", lambda url, record: 1)

    with client_with(settings) as client:
        response = client.post("/api/ask", json={"question": "问题"})

    assert response.status_code == 200
    assert response.json()["run_id"] == 1


def test_ask_endpoint_still_answers_when_run_record_fails(monkeypatch: Any) -> None:
    settings = Settings(database_url="postgresql://localhost/test")
    monkeypatch.setattr(
        agent_api, "ask_agent", lambda settings, question, history=None: fake_result(question)
    )

    def failing_record(url: str, record: dict[str, Any]) -> int:
        raise RuntimeError("database is down")

    monkeypatch.setattr(agent_api, "record_run", failing_record)

    with client_with(settings) as client:
        response = client.post("/api/ask", json={"question": "问题"})

    assert response.status_code == 200
    assert response.json()["answer"] == "回答 [1]"
    assert response.json()["run_id"] is None


def test_ask_endpoint_rejects_invalid_history() -> None:
    settings = Settings(database_url="postgresql://localhost/test")
    with client_with(settings) as client:
        empty_question = client.post(
            "/api/ask", json={"question": "问题", "history": [{"question": "", "answer": "答"}]}
        )
        too_many = client.post(
            "/api/ask",
            json={"question": "问题", "history": [{"question": "问", "answer": "答"}] * 51},
        )

    assert empty_question.status_code == 422
    assert too_many.status_code == 422


def sample_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "run_id": 3,
        "created_at": datetime(2026, 12, 15, 0, 30, tzinfo=UTC),
        "question": "问题",
        "history_turns": 0,
        "answer": "回答 [1]",
        "model": "qwen3.8-flash",
        "tool_calls": [{"tool": "search_notes", "input": "问题"}],
        "chunk_ids": [1],
        "input_tokens": 5000,
        "cached_input_tokens": 2000,
        "output_tokens": 200,
        "embedding_tokens": 30,
        "cost": "0.000955",  # 数据库的 NUMERIC 读出来是 Decimal，这里用字符串模拟
        "context_token_budget": 16000,
        "max_input_tokens": 4000,
        "trimmed_calls": 1,
    }
    row.update(overrides)
    return row


def test_runs_endpoint_lists_recent_runs(monkeypatch: Any) -> None:
    settings = Settings(database_url="postgresql://localhost/test")
    queries: list[int] = []

    def fake_list_runs(url: str, limit: int) -> list[dict[str, Any]]:
        queries.append(limit)
        return [sample_row(run_id=4), sample_row()]

    monkeypatch.setattr(runs_api, "list_runs", fake_list_runs)

    with client_with(settings) as client:
        response = client.get("/api/runs?limit=5")
        rejected = client.get("/api/runs?limit=101")

    assert response.status_code == 200
    body = response.json()
    assert [item["run_id"] for item in body] == [4, 3]
    assert body[0]["cost"] == 0.000955
    assert body[0]["tool_calls"] == [{"tool": "search_notes", "input": "问题"}]
    assert body[0]["created_at"] == "2026-12-15T00:30:00Z"
    assert queries == [5]
    assert rejected.status_code == 422


def test_runs_summary_endpoint_aggregates_by_day(monkeypatch: Any) -> None:
    settings = Settings(database_url="postgresql://localhost/test")
    summary = {
        "days": 7,
        "runs": 2,
        "input_tokens": 9000,
        "cached_input_tokens": 3000,
        "output_tokens": 400,
        "embedding_tokens": 60,
        "cost": 0.0019,
        "by_day": [{"date": "2026-12-15", "runs": 2, "cost": 0.0019}],
    }
    queries: list[int] = []

    def fake_summarize(url: str, days: int) -> dict[str, Any]:
        queries.append(days)
        return summary

    monkeypatch.setattr(runs_api, "summarize_runs", fake_summarize)

    with client_with(settings) as client:
        response = client.get("/api/runs/summary")
        rejected = client.get("/api/runs/summary?days=0")

    assert response.status_code == 200
    assert response.json() == summary
    assert queries == [7]
    assert rejected.status_code == 422


def test_runs_endpoints_report_502_when_database_is_unavailable(monkeypatch: Any) -> None:
    settings = Settings(database_url="postgresql://localhost/test")

    def failing(url: str, value: int) -> Any:
        raise RuntimeError("database is down")

    monkeypatch.setattr(runs_api, "list_runs", failing)
    monkeypatch.setattr(runs_api, "summarize_runs", failing)

    with client_with(settings) as client:
        assert client.get("/api/runs").status_code == 502
        assert client.get("/api/runs/summary").status_code == 502


def test_ask_endpoint_returns_504_when_the_model_times_out(monkeypatch: Any) -> None:
    def timed_out(settings: Settings, question: str, history: Any = None) -> dict[str, Any]:
        raise APITimeoutError(request=cast(Any, httpx.Request("POST", "https://chat.test/v1")))

    monkeypatch.setattr(agent_api, "ask_agent", timed_out)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="postgresql://localhost/test"
    )
    with TestClient(app) as client:
        response = client.post("/api/ask", json={"question": "问题"})

    assert response.status_code == 504
    assert "超时" in response.json()["detail"]


def pending_result(question: str) -> dict[str, Any]:
    result = fake_result(question)
    result.update(
        status="pending_confirmation",
        confirmation_id="abc123",
        actions=[
            {
                "tool": "overwrite_note",
                "action": "覆盖",
                "filename": "note.md",
                "preview": "新内容",
            }
        ],
        answer="",
        citations=[],
    )
    return result


def test_ask_endpoint_returns_pending_confirmation_without_recording_run(
    monkeypatch: Any,
) -> None:
    settings = Settings(database_url="postgresql://localhost/test")
    monkeypatch.setattr(
        agent_api, "ask_agent", lambda settings, question, history=None: pending_result(question)
    )
    recorded: list[dict[str, Any]] = []

    def fake_record(url: str, record: dict[str, Any]) -> int:
        recorded.append(record)
        return 1

    monkeypatch.setattr(agent_api, "record_run", fake_record)

    with client_with(settings) as client:
        response = client.post("/api/ask", json={"question": "覆盖笔记"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "pending_confirmation"
    assert body["confirmation"] == {
        "confirmation_id": "abc123",
        "actions": [
            {
                "tool": "overwrite_note",
                "action": "覆盖",
                "filename": "note.md",
                "preview": "新内容",
            }
        ],
    }
    assert body["answer"] == ""
    # 待确认的运行还没有最终回答，不写运行记录
    assert body["run_id"] is None
    assert recorded == []


def test_confirm_endpoint_resumes_and_records_run(monkeypatch: Any) -> None:
    settings = Settings(database_url="postgresql://localhost/test")
    seen: list[tuple[str, bool]] = []

    def fake_confirm(confirmation_id: str, approved: bool) -> dict[str, Any]:
        seen.append((confirmation_id, approved))
        return fake_result("覆盖笔记")

    monkeypatch.setattr(agent_api, "confirm_agent", fake_confirm)
    recorded: list[dict[str, Any]] = []

    def fake_record(url: str, record: dict[str, Any]) -> int:
        recorded.append(record)
        return 9

    monkeypatch.setattr(agent_api, "record_run", fake_record)

    with client_with(settings) as client:
        response = client.post(
            "/api/ask/confirm", json={"confirmation_id": "abc123", "approved": True}
        )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["confirmation"] is None
    assert body["run_id"] == 9
    assert seen == [("abc123", True)]
    assert recorded[0]["question"] == "覆盖笔记"


def test_confirm_endpoint_returns_404_for_unknown_confirmation(monkeypatch: Any) -> None:
    settings = Settings(database_url="postgresql://localhost/test")

    def missing(confirmation_id: str, approved: bool) -> dict[str, Any]:
        raise KeyError(confirmation_id)

    monkeypatch.setattr(agent_api, "confirm_agent", missing)

    with client_with(settings) as client:
        response = client.post(
            "/api/ask/confirm", json={"confirmation_id": "gone", "approved": False}
        )

    assert response.status_code == 404
    assert "过期" in response.json()["detail"]
