"""可信源文件校验与登记。"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

MIN_DOCUMENT_CHARS = 200
SOURCE_ROOTS = {"yuque": "yuque_docs", "github": "project_docs"}


@dataclass(frozen=True)
class SourceDocument:
    title: str
    source_path: str
    source_type: str
    content: str
    content_hash: str


@dataclass(frozen=True)
class RejectedDocument:
    source_path: str
    reason: str


def load_documents(
    root: Path, source_type: str
) -> tuple[list[SourceDocument], list[RejectedDocument]]:
    """读取 UTF-8 Markdown，返回可入库文件及拦截原因。"""
    accepted: list[SourceDocument] = []
    rejected: list[RejectedDocument] = []
    if not root.exists():
        return accepted, [RejectedDocument(root.as_posix(), "目录不存在")]
    for path in sorted(root.rglob("*.md")):
        try:
            relative = path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            relative = path.resolve().as_posix()
        source_root = SOURCE_ROOTS.get(source_type)
        if (
            source_root
            and not Path(relative).is_absolute()
            and relative != source_root
            and not relative.startswith(f"{source_root}/")
        ):
            relative = f"{source_root}/{relative}"
        try:
            raw = path.read_bytes()
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            rejected.append(RejectedDocument(relative, "不是 UTF-8 编码"))
            continue
        digest = hashlib.sha256(raw).hexdigest()
        if len(content.strip()) < MIN_DOCUMENT_CHARS:
            rejected.append(RejectedDocument(relative, f"少于 {MIN_DOCUMENT_CHARS} 个字符"))
            continue
        accepted.append(SourceDocument(path.stem, relative, source_type, content, digest))
    return accepted, rejected
