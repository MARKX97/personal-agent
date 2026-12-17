"""M8 门禁测试：未确认的危险操作被拦截；确认/拒绝后正确恢复（D-038）。"""

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from knowledge_assistant.ai.agent import service
from knowledge_assistant.config import Settings


class FakeToolCallingModel(GenericFakeChatModel):
    def bind_tools(self, tools: Any, *, tool_choice: Any = None, **kwargs: Any) -> Any:
        return self.bind(tools=list(tools))


def tool_call(name: str, args: dict[str, Any], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
    )


def install_model(monkeypatch: Any, script: list[AIMessage]) -> None:
    model = FakeToolCallingModel(messages=iter(script))
    monkeypatch.setattr(service, "ChatOpenAI", lambda **kwargs: model)


def settings_for(tmp_path: Path) -> Settings:
    return Settings(
        database_url="postgresql://localhost/test",
        chat_api_key="test",
        agent_notes_dir=str(tmp_path / "agent_notes"),
        _env_file=None,
    )


@pytest.fixture(autouse=True)
def clean_pending_registry() -> Any:
    yield
    with service._pending_lock:
        service._pending_runs.clear()


def test_create_note_executes_directly(monkeypatch: Any, tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    install_model(
        monkeypatch,
        [
            tool_call("create_note", {"filename": "防抖.md", "content": "防抖笔记"}, "c1"),
            AIMessage(content="已创建笔记 防抖.md。"),
        ],
    )

    result = service.ask_agent(settings, "把防抖笔记存下来")

    assert result["status"] == "completed"
    assert (tmp_path / "agent_notes" / "防抖.md").read_text(encoding="utf-8") == "防抖笔记"
    assert result["answer"] == "已创建笔记 防抖.md。"
    assert result["tool_calls"] == [{"tool": "create_note", "input": "防抖.md（4 字符）"}]


def test_append_note_executes_directly(monkeypatch: Any, tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    notes = tmp_path / "agent_notes"
    notes.mkdir()
    (notes / "a.md").write_text("原内容", encoding="utf-8")
    install_model(
        monkeypatch,
        [
            tool_call("append_note", {"filename": "a.md", "content": "补充"}, "c1"),
            AIMessage(content="已追加。"),
        ],
    )

    result = service.ask_agent(settings, "补充笔记")

    assert result["status"] == "completed"
    assert (notes / "a.md").read_text(encoding="utf-8") == "原内容\n\n补充"


def test_unconfirmed_overwrite_is_blocked(monkeypatch: Any, tmp_path: Path) -> None:
    """M8 门禁：危险操作在确认前暂停，文件不被改动。"""
    settings = settings_for(tmp_path)
    notes = tmp_path / "agent_notes"
    notes.mkdir()
    (notes / "a.md").write_text("原内容", encoding="utf-8")
    install_model(
        monkeypatch,
        [
            tool_call("overwrite_note", {"filename": "a.md", "content": "新内容"}, "c1"),
            AIMessage(content="已覆盖。"),
        ],
    )

    result = service.ask_agent(settings, "覆盖笔记")

    assert result["status"] == "pending_confirmation"
    assert result["actions"] == [
        {"tool": "overwrite_note", "action": "覆盖", "filename": "a.md", "preview": "新内容"}
    ]
    # 门禁核心：没有人工确认，文件必须保持原样
    assert (notes / "a.md").read_text(encoding="utf-8") == "原内容"
    assert result["answer"] == ""
    with service._pending_lock:
        assert result["confirmation_id"] in service._pending_runs


def test_rejected_overwrite_keeps_file_unchanged(monkeypatch: Any, tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    notes = tmp_path / "agent_notes"
    notes.mkdir()
    (notes / "a.md").write_text("原内容", encoding="utf-8")
    install_model(
        monkeypatch,
        [
            tool_call("overwrite_note", {"filename": "a.md", "content": "新内容"}, "c1"),
            AIMessage(content="你拒绝了覆盖，文件未改动。"),
        ],
    )

    pending = service.ask_agent(settings, "覆盖笔记")
    result = service.confirm_agent(pending["confirmation_id"], approved=False)

    assert result["status"] == "completed"
    assert (notes / "a.md").read_text(encoding="utf-8") == "原内容"
    assert result["answer"] == "你拒绝了覆盖，文件未改动。"
    assert result["tool_calls"][0]["input"].endswith("（人工确认：拒绝）")
    # 完成后注册表清空，同一确认不能重复使用
    with pytest.raises(KeyError):
        service.confirm_agent(pending["confirmation_id"], approved=True)


def test_approved_overwrite_executes(monkeypatch: Any, tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    notes = tmp_path / "agent_notes"
    notes.mkdir()
    (notes / "a.md").write_text("原内容", encoding="utf-8")
    install_model(
        monkeypatch,
        [
            tool_call("overwrite_note", {"filename": "a.md", "content": "新内容"}, "c1"),
            AIMessage(content="已覆盖 a.md。"),
        ],
    )

    pending = service.ask_agent(settings, "覆盖笔记")
    result = service.confirm_agent(pending["confirmation_id"], approved=True)

    assert result["status"] == "completed"
    assert (notes / "a.md").read_text(encoding="utf-8") == "新内容"
    assert result["tool_calls"][0]["input"].endswith("（人工确认：同意）")


def test_delete_requires_confirmation(monkeypatch: Any, tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    notes = tmp_path / "agent_notes"
    notes.mkdir()
    (notes / "a.md").write_text("要删的内容", encoding="utf-8")
    install_model(
        monkeypatch,
        [
            tool_call("delete_note", {"filename": "a.md"}, "c1"),
            AIMessage(content="已删除 a.md。"),
        ],
    )

    pending = service.ask_agent(settings, "删除笔记")
    assert pending["status"] == "pending_confirmation"
    assert pending["actions"][0]["preview"] == "要删的内容"
    assert (notes / "a.md").exists()

    result = service.confirm_agent(pending["confirmation_id"], approved=True)
    assert result["status"] == "completed"
    assert not (notes / "a.md").exists()


def test_path_escape_is_blocked_without_confirmation(monkeypatch: Any, tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    install_model(
        monkeypatch,
        [
            tool_call("create_note", {"filename": "../evil.md", "content": "坏内容"}, "c1"),
            AIMessage(content="路径不合法，未写入。"),
        ],
    )

    result = service.ask_agent(settings, "写文件")

    assert result["status"] == "completed"
    assert not (tmp_path / "evil.md").exists()
    assert not (tmp_path / "agent_notes" / "evil.md").exists()


def test_replay_does_not_repeat_low_risk_writes(monkeypatch: Any, tmp_path: Path) -> None:
    """同一批工具调用里低风险写排在危险操作前面：恢复重放时追加只执行一次。"""
    settings = settings_for(tmp_path)
    notes = tmp_path / "agent_notes"
    notes.mkdir()
    (notes / "a.md").write_text("原内容", encoding="utf-8")
    (notes / "b.md").write_text("B 原内容", encoding="utf-8")
    batch = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "append_note",
                "args": {"filename": "a.md", "content": "补充"},
                "id": "c1",
                "type": "tool_call",
            },
            {
                "name": "overwrite_note",
                "args": {"filename": "b.md", "content": "B 新内容"},
                "id": "c2",
                "type": "tool_call",
            },
        ],
    )
    install_model(monkeypatch, [batch, AIMessage(content="完成。")])

    pending = service.ask_agent(settings, "整理笔记")
    assert pending["status"] == "pending_confirmation"
    # 暂停时低风险写已执行一次
    assert (notes / "a.md").read_text(encoding="utf-8") == "原内容\n\n补充"

    service.confirm_agent(pending["confirmation_id"], approved=True)

    # 重放没有把追加再执行一遍
    assert (notes / "a.md").read_text(encoding="utf-8") == "原内容\n\n补充"
    assert (notes / "b.md").read_text(encoding="utf-8") == "B 新内容"


def test_confirm_unknown_id_raises_key_error() -> None:
    with pytest.raises(KeyError):
        service.confirm_agent("no-such-id", approved=True)


def test_concurrent_confirm_only_resumes_once(monkeypatch: Any, tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    notes = tmp_path / "agent_notes"
    notes.mkdir()
    (notes / "a.md").write_text("原内容", encoding="utf-8")
    install_model(
        monkeypatch,
        [
            tool_call("overwrite_note", {"filename": "a.md", "content": "新内容"}, "c1"),
            AIMessage(content="已覆盖。"),
        ],
    )
    pending = service.ask_agent(settings, "覆盖笔记")

    def confirm(approved: bool) -> dict[str, Any]:
        return service.confirm_agent(pending["confirmation_id"], approved=approved)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(confirm, True),
            executor.submit(confirm, False),
        ]
        successes: list[dict[str, Any]] = []
        key_errors: list[KeyError] = []
        for future in futures:
            try:
                successes.append(future.result())
            except KeyError as exc:
                key_errors.append(exc)

    assert len(successes) == 1
    assert len(key_errors) == 1


def test_expired_pending_run_is_rejected(monkeypatch: Any, tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    notes = tmp_path / "agent_notes"
    notes.mkdir()
    (notes / "a.md").write_text("原内容", encoding="utf-8")
    install_model(
        monkeypatch,
        [
            tool_call("overwrite_note", {"filename": "a.md", "content": "新内容"}, "c1"),
            AIMessage(content="已覆盖。"),
        ],
    )
    pending = service.ask_agent(settings, "覆盖笔记")
    with service._pending_lock:
        service._pending_runs[pending["confirmation_id"]].created_at -= (
            service.PENDING_TTL_SECONDS + 1
        )

    with pytest.raises(KeyError):
        service.confirm_agent(pending["confirmation_id"], approved=True)
    assert (notes / "a.md").read_text(encoding="utf-8") == "原内容"


def test_pending_registry_evicts_oldest_beyond_capacity() -> None:
    now = time.monotonic()
    for index in range(service.MAX_PENDING_RUNS + 1):
        pending = service._PendingRun(
            confirmation_id=f"id-{index}",
            ctx=service._RunContext(),
            graph=None,
            config={},
            settings=settings_for(Path("/tmp")),
            model=None,  # type: ignore[arg-type]
            question="q",
            history_turns=0,
            created_at=now + index,
        )
        service._register_pending(pending)

    with service._pending_lock:
        assert len(service._pending_runs) == service.MAX_PENDING_RUNS
        assert "id-0" not in service._pending_runs
        assert f"id-{service.MAX_PENDING_RUNS}" in service._pending_runs
