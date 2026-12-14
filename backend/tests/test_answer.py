import json
from email.message import Message
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import pytest

from knowledge_assistant.ai.retrieval.answer import answer_question, complete_answer
from knowledge_assistant.ai.retrieval.search import RetrievedChunk
from knowledge_assistant.config import Settings


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        database_url="postgresql://user:password@localhost:5432/knowledge",
        chat_api_key="test-key",
        chat_model="test-model",
    )


def _chunk() -> RetrievedChunk:
    return RetrievedChunk(17, "React", "react.md", "Hooks", "useEffect", 0.1)


def test_complete_answer_posts_chat_request_and_parses_response() -> None:
    response = MagicMock()
    response.read.return_value = json.dumps(
        {"choices": [{"message": {"content": "useEffect runs after render [1]"}}]}
    ).encode()
    http_response = MagicMock()
    http_response.__enter__.return_value = response

    with patch(
        "knowledge_assistant.ai.retrieval.answer.urlopen", return_value=http_response
    ) as urlopen_mock:
        answer = complete_answer("何时运行？", "[1] 证据", _settings())

    request = urlopen_mock.call_args.args[0]
    body = json.loads(request.data)
    assert answer == "useEffect runs after render [1]"
    # 不修改配置时，单次请求最多等待 60 秒
    assert urlopen_mock.call_args.kwargs["timeout"] == 60
    assert request.full_url == (
        "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    )
    assert request.get_header("Authorization") == "Bearer test-key"
    assert body["model"] == "test-model"
    assert "何时运行？" in body["messages"][1]["content"]
    assert "[1] 证据" in body["messages"][1]["content"]


def test_complete_answer_reports_http_errors() -> None:
    error = HTTPError(
        "https://api.deepseek.com/chat/completions", 401, "unauthorized", Message(), None
    )
    with (
        patch("knowledge_assistant.ai.retrieval.answer.urlopen", side_effect=error),
        pytest.raises(RuntimeError, match="Chat 请求失败"),
    ):
        complete_answer("问题", "证据", _settings())


@pytest.mark.parametrize("answer", ["结论 [1]", "没有引用", "结论 [2]"])
def test_answer_question_validates_model_citations(answer: str) -> None:
    conn = MagicMock()
    conn_context = MagicMock()
    conn_context.__enter__.return_value = conn
    with (
        patch("knowledge_assistant.ai.retrieval.answer.get_connection", return_value=conn_context),
        patch("knowledge_assistant.ai.retrieval.answer.search_chunks", return_value=[_chunk()]),
        patch("knowledge_assistant.ai.retrieval.answer.complete_answer", return_value=answer),
    ):
        if answer == "结论 [1]":
            assert answer_question(_settings(), "问题") == (answer, [_chunk()])
        else:
            with pytest.raises(ValueError):
                answer_question(_settings(), "问题")


def test_answer_question_skips_chat_when_retrieval_is_empty() -> None:
    conn_context = MagicMock()
    with (
        patch("knowledge_assistant.ai.retrieval.answer.get_connection", return_value=conn_context),
        patch("knowledge_assistant.ai.retrieval.answer.search_chunks", return_value=[]),
        patch("knowledge_assistant.ai.retrieval.answer.complete_answer") as complete_mock,
    ):
        result = answer_question(_settings(), "问题")

    assert result == ("知识库中没有找到相关证据。", [])
    complete_mock.assert_not_called()


def test_complete_answer_waits_no_longer_than_the_configured_timeout() -> None:
    response = MagicMock()
    response.read.return_value = json.dumps(
        {"choices": [{"message": {"content": "证据不足，无法回答。"}}]}
    ).encode()
    http_response = MagicMock()
    http_response.__enter__.return_value = response
    settings = Settings(
        database_url="postgresql://localhost/test",
        chat_api_key="test",
        request_timeout_seconds=3,
    )

    with patch(
        "knowledge_assistant.ai.retrieval.answer.urlopen", return_value=http_response
    ) as urlopen_mock:
        complete_answer("问题？", "[1] 证据", settings)

    assert urlopen_mock.call_args.kwargs["timeout"] == 3
