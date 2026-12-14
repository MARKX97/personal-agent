from typing import Any

from fastapi.testclient import TestClient

from knowledge_assistant.api import agent as agent_api
from knowledge_assistant.api.app import create_app
from knowledge_assistant.api.health import get_settings
from knowledge_assistant.config import Settings


def test_ask_endpoint_returns_answer_citations_and_tool_calls(monkeypatch: Any) -> None:
    settings = Settings(database_url="postgresql://localhost/test")
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    monkeypatch.setattr(
        agent_api,
        "ask_agent",
        lambda settings, question: {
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
        },
    )
    client = TestClient(app)

    response = client.post("/api/ask", json={"question": "问题"})

    assert response.status_code == 200
    assert response.json()["answer"] == "回答 [1]"
    assert response.json()["citations"][0]["chunk_id"] == 1
    assert response.json()["tool_calls"] == [{"tool": "search_notes", "input": "问题"}]
