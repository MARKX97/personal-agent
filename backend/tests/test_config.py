import pytest
from pydantic import ValidationError

from knowledge_assistant.config import Settings

# _env_file=None：不读取 backend/.env，保证测试结果只取决于这里设置的环境变量


def test_settings_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/yuque_rag")
    settings = Settings(_env_file=None)
    assert settings.database_url == "postgresql://u:p@db:5432/yuque_rag"
    assert settings.log_level == "INFO"
    assert settings.embedding_model == "text-embedding-v4"
    assert settings.embedding_dimensions == 1024
    assert settings.chat_base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert settings.chat_model == "qwen3.8-flash"


def test_settings_log_level_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/yuque_rag")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    assert Settings(_env_file=None).log_level == "DEBUG"


def test_settings_require_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_budget_and_price_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/yuque_rag")
    settings = Settings(_env_file=None)
    assert settings.context_token_budget == 16000
    assert settings.evidence_keep_chars == 200
    assert settings.chat_input_price_per_m_tokens == 0.8
    assert settings.chat_cached_input_price_per_m_tokens == 0.1
    assert settings.chat_output_price_per_m_tokens == 2.7
    assert settings.embedding_price_per_m_tokens == 0.5
    assert settings.request_timeout_seconds == 60


def test_settings_reject_non_positive_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/yuque_rag")
    monkeypatch.setenv("CONTEXT_TOKEN_BUDGET", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_reject_non_positive_request_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/yuque_rag")
    monkeypatch.setenv("REQUEST_TIMEOUT_SECONDS", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
