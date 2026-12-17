"""M8 本地写操作：agent_notes/ 目录的路径校验与文件读写（D-038）。

权限分级：只读和低风险写（新建、追加）直接执行；覆盖、删除必须经人工确认
（确认流程在 service.py 的工具里，本模块只做文件操作和路径边界）。
两个可信源目录（yuque_docs/、project_docs/）一律禁写，确认了也不放行。
"""

from pathlib import Path

# 仓库根目录：本文件位于 backend/src/knowledge_assistant/ai/agent/，向上五级。
# 容器里代码在 /app/src/ 下，算出来的根目录不对，所以 compose 显式设置 AGENT_NOTES_DIR。
REPO_ROOT = Path(__file__).resolve().parents[5]
TRUSTED_SOURCE_DIRS: tuple[Path, ...] = (
    REPO_ROOT / "yuque_docs",
    REPO_ROOT / "project_docs",
)
NOTE_SUFFIX = ".md"
MAX_NOTE_CHARS = 50_000


class NotePathError(ValueError):
    """写路径违反安全边界：一律禁止，人工确认也不放行。"""


def resolve_notes_root(agent_notes_dir: str) -> Path:
    """解析笔记根目录；它不能与可信源目录重叠、包含可信源或被可信源包含。"""
    root = Path(agent_notes_dir)
    if not root.is_absolute():
        root = REPO_ROOT / root
    root = root.resolve()
    for trusted in TRUSTED_SOURCE_DIRS:
        trusted = trusted.resolve()
        if root == trusted or root.is_relative_to(trusted) or trusted.is_relative_to(root):
            raise NotePathError("agent_notes 目录不能与只读可信源目录重叠或互相包含")
    return root


def validate_note_path(root: Path, filename: str) -> Path:
    """校验目标路径：agent_notes 内的相对路径、.md 后缀、不逃逸、不碰可信源。"""
    name = filename.strip()
    if not name:
        raise NotePathError("文件名不能为空")
    path = Path(name)
    if path.is_absolute():
        raise NotePathError("只允许 agent_notes 目录内的相对路径")
    if ".." in path.parts:
        raise NotePathError("路径中不允许出现 ..")
    if path.suffix != NOTE_SUFFIX:
        raise NotePathError("只允许操作 .md 笔记文件")
    # resolve 会展开符号链接：指向目录外的链接在这里被识破
    target = (root / path).resolve()
    if not target.is_relative_to(root):
        raise NotePathError("路径逃逸出 agent_notes 目录")
    for trusted in TRUSTED_SOURCE_DIRS:
        trusted = trusted.resolve()
        if target == trusted or target.is_relative_to(trusted):
            raise NotePathError("可信源目录是只读的，禁止写入")
    return target


def validate_content(content: str) -> None:
    if not content.strip():
        raise ValueError("写入内容不能为空")
    if len(content) > MAX_NOTE_CHARS:
        raise ValueError(f"写入内容超过 {MAX_NOTE_CHARS} 字符上限")


def list_notes(root: Path) -> list[tuple[str, int]]:
    """列出目录内全部 .md 笔记的相对路径和字节数；目录不存在时返回空列表。"""
    if not root.exists():
        return []
    return sorted(
        (str(p.relative_to(root)), p.stat().st_size)
        for p in root.rglob(f"*{NOTE_SUFFIX}")
        if p.is_file()
    )


def create_note(root: Path, filename: str, content: str) -> Path:
    """新建笔记；目标已存在时报错，绝不覆盖（覆盖必须走人工确认的 overwrite_note）。"""
    target = validate_note_path(root, filename)
    validate_content(content)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("x", encoding="utf-8") as handle:
            handle.write(content)
    except FileExistsError as exc:
        raise FileExistsError(
            f"{filename} 已存在：追加用 append_note，覆盖用 overwrite_note"
        ) from exc
    return target


def append_note(root: Path, filename: str, content: str) -> Path:
    """向已有笔记末尾追加内容；目标不存在时报错（新建走 create_note）。"""
    target = validate_note_path(root, filename)
    validate_content(content)
    if not target.exists():
        raise FileNotFoundError(f"{filename} 不存在：先用 create_note 新建")
    with target.open("a", encoding="utf-8") as handle:
        handle.write("\n\n" + content)
    return target


def overwrite_note(root: Path, filename: str, content: str) -> Path:
    """覆盖已有笔记。调用方必须先取得人工确认（D-038）。"""
    target = validate_note_path(root, filename)
    validate_content(content)
    if not target.exists():
        raise FileNotFoundError(f"{filename} 不存在：新建用 create_note")
    target.write_text(content, encoding="utf-8")
    return target


def delete_note(root: Path, filename: str) -> Path:
    """删除已有笔记。调用方必须先取得人工确认（D-038）。"""
    target = validate_note_path(root, filename)
    if not target.exists():
        raise FileNotFoundError(f"{filename} 不存在，无需删除")
    target.unlink()
    return target
