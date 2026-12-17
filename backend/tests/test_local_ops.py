"""M8 路径边界与文件操作的单元测试（D-038）。"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from knowledge_assistant.ai.agent import local_ops


def test_create_and_append_and_list(tmp_path: Path) -> None:
    root = tmp_path / "agent_notes"
    local_ops.create_note(root, "前端/防抖.md", "防抖笔记")
    local_ops.append_note(root, "前端/防抖.md", "补充内容")

    assert (root / "前端/防抖.md").read_text(encoding="utf-8") == "防抖笔记\n\n补充内容"
    assert local_ops.list_notes(root) == [("前端/防抖.md", len("防抖笔记\n\n补充内容".encode()))]


def test_create_never_overwrites_existing_file(tmp_path: Path) -> None:
    root = tmp_path / "agent_notes"
    local_ops.create_note(root, "a.md", "原内容")

    with pytest.raises(FileExistsError):
        local_ops.create_note(root, "a.md", "新内容")

    assert (root / "a.md").read_text(encoding="utf-8") == "原内容"


def test_create_is_safe_when_two_calls_race(tmp_path: Path) -> None:
    root = tmp_path / "agent_notes"

    def create(content: str) -> Path:
        return local_ops.create_note(root, "a.md", content)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(create, "内容一"),
            executor.submit(create, "内容二"),
        ]
        results: list[Path] = []
        errors: list[BaseException] = []
        for future in futures:
            try:
                results.append(future.result())
            except BaseException as exc:
                errors.append(exc)

    assert len(results) == 1
    assert len(errors) == 1
    assert isinstance(errors[0], FileExistsError)


def test_append_requires_existing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        local_ops.append_note(tmp_path, "missing.md", "内容")


def test_overwrite_and_delete_require_existing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        local_ops.overwrite_note(tmp_path, "missing.md", "内容")
    with pytest.raises(FileNotFoundError):
        local_ops.delete_note(tmp_path, "missing.md")

    local_ops.create_note(tmp_path, "a.md", "原内容")
    local_ops.overwrite_note(tmp_path, "a.md", "新内容")
    assert (tmp_path / "a.md").read_text(encoding="utf-8") == "新内容"
    local_ops.delete_note(tmp_path, "a.md")
    assert not (tmp_path / "a.md").exists()


@pytest.mark.parametrize(
    "filename",
    [
        "",
        "   ",
        "../escape.md",
        "a/../../escape.md",
        "/tmp/absolute.md",
        "note.txt",
        "note",
    ],
)
def test_forbidden_paths_are_rejected(tmp_path: Path, filename: str) -> None:
    with pytest.raises(local_ops.NotePathError):
        local_ops.validate_note_path(tmp_path, filename)


def test_symlink_escape_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "agent_notes"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)

    with pytest.raises(local_ops.NotePathError):
        local_ops.validate_note_path(root, "link/evil.md")


def test_trusted_source_dirs_are_forbidden_even_inside_root(tmp_path: Path) -> None:
    # 把"仓库根目录"指到 tmp_path，可信源目录就在它下面
    trusted = tmp_path / "yuque_docs"
    trusted.mkdir()
    original: tuple[Path, ...] = local_ops.TRUSTED_SOURCE_DIRS
    try:
        local_ops.TRUSTED_SOURCE_DIRS = (trusted,)
        with pytest.raises(local_ops.NotePathError):
            local_ops.validate_note_path(tmp_path, "yuque_docs/笔记.md")
        # 笔记根目录本身落在可信源里、或包含可信源，都不允许
        with pytest.raises(local_ops.NotePathError):
            local_ops.resolve_notes_root(str(trusted / "notes"))
        with pytest.raises(local_ops.NotePathError):
            local_ops.resolve_notes_root(str(tmp_path))
    finally:
        local_ops.TRUSTED_SOURCE_DIRS = original


def test_relative_notes_root_resolves_against_repo_root() -> None:
    root = local_ops.resolve_notes_root("agent_notes")
    assert root == local_ops.REPO_ROOT / "agent_notes"


def test_content_limits(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        local_ops.create_note(tmp_path, "a.md", "   ")
    with pytest.raises(ValueError):
        local_ops.create_note(tmp_path, "a.md", "字" * (local_ops.MAX_NOTE_CHARS + 1))
    assert not (tmp_path / "a.md").exists()


def test_list_notes_on_missing_directory(tmp_path: Path) -> None:
    assert local_ops.list_notes(tmp_path / "missing") == []
