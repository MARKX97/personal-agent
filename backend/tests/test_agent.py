from contextlib import nullcontext
from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from knowledge_assistant.ai.agent import service
from knowledge_assistant.ai.retrieval.search import RetrievedChunk
from knowledge_assistant.config import Settings


def test_agent_runs_search_tool_and_returns_citation(monkeypatch: Any) -> None:
    chunk = RetrievedChunk(1, "JS", "JS.md", "异步", "防抖实现", 0.1)
    monkeypatch.setattr(service, "get_connection", lambda _: nullcontext(object()))
    monkeypatch.setattr(service, "search_chunks", lambda *args: [chunk])

    class FakeToolCallingModel(GenericFakeChatModel):
        def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
            return self

    fake_model = FakeToolCallingModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "search_notes",
                            "args": {"query": "防抖"},
                            "id": "call-search",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(content="防抖应在停止触发后执行。[1]"),
            ]
        )
    )
    monkeypatch.setattr(service, "ChatOpenAI", lambda **kwargs: fake_model)
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")

    result = service.ask_agent(settings, "防抖怎么实现？")

    assert result["answer"] == "防抖应在停止触发后执行。[1]"
    assert result["citations"] == [chunk]
    assert result["tool_calls"] == [{"tool": "search_notes", "input": "防抖"}]


def test_agent_rejects_empty_question() -> None:
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")

    try:
        service.ask_agent(settings, "  ")
    except ValueError as exc:
        assert str(exc) == "问题不能为空"
    else:
        raise AssertionError("Expected empty question to be rejected")


def test_tool_retries_transient_failure() -> None:
    attempts = 0

    def flaky_action() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise RuntimeError("temporary failure")
        return "ok"

    assert service.retry_tool(flaky_action) == "ok"
    assert attempts == 3


def test_abstention_detector_recognizes_insufficient_evidence() -> None:
    assert service.signals_abstention("知识库没有明确记录这个结论，证据不足。")
    assert service.signals_abstention("知识库里没有给 RSC 一个完整、独立的定义。")
    assert service.signals_abstention("这个资料我无法据此回答。")
    assert not service.signals_abstention("可以用虚拟滚动。笔记中没有实现细节，具体做法不知道。")
    assert not service.signals_abstention("根据笔记中的说明，可以这样实现。")


def test_agent_refuses_when_model_answers_without_evidence(monkeypatch: Any) -> None:
    class FakeToolCallingModel(GenericFakeChatModel):
        def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
            return self

    monkeypatch.setattr(
        service,
        "ChatOpenAI",
        lambda **kwargs: FakeToolCallingModel(
            messages=iter([AIMessage(content="凭经验可以回答。")])
        ),
    )
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")

    result = service.ask_agent(settings, "没有证据的问题")

    assert result["answer"] == "知识库中没有找到相关证据，暂时无法回答。"
    assert result["citations"] == []


def test_agent_refuses_uncited_answer_when_evidence_exists(monkeypatch: Any) -> None:
    chunk = RetrievedChunk(1, "JS", "JS.md", "异步", "防抖实现", 0.1)
    monkeypatch.setattr(service, "get_connection", lambda _: nullcontext(object()))
    monkeypatch.setattr(service, "search_chunks", lambda *args: [chunk])

    class FakeToolCallingModel(GenericFakeChatModel):
        def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
            return self

    model = FakeToolCallingModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "search_notes",
                            "args": {"query": "防抖"},
                            "id": "call-search",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(content="防抖可以用定时器实现。"),
            ]
        )
    )
    monkeypatch.setattr(service, "ChatOpenAI", lambda **kwargs: model)
    settings = Settings(database_url="postgresql://localhost/test", chat_api_key="test")

    result = service.ask_agent(settings, "防抖怎么实现？")

    assert "缺少可校验的引用" in result["answer"]
    assert result["citations"] == [chunk]
