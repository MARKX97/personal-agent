"""按 Markdown 标题层级切块。"""

import re

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
HEADING_EMPHASIS_RE = re.compile(r"^(\*{1,2}|_{1,2})(.+?)\1$")
MAX_CHUNK_CHARS = 1200


def _split_long_paragraph(paragraph: str) -> list[str]:
    """在行或空格边界拆分超长段落；没有边界时按字符上限硬切。"""
    pieces: list[str] = []
    while len(paragraph) > MAX_CHUNK_CHARS:
        boundary = paragraph.rfind("\n", 0, MAX_CHUNK_CHARS + 1)
        if boundary < MAX_CHUNK_CHARS // 2:
            boundary = paragraph.rfind(" ", 0, MAX_CHUNK_CHARS + 1)
        if boundary < MAX_CHUNK_CHARS // 2:
            boundary = MAX_CHUNK_CHARS
        pieces.append(paragraph[:boundary].strip())
        paragraph = paragraph[boundary:].strip()
    if paragraph:
        pieces.append(paragraph)
    return pieces


def chunk_markdown(content: str) -> list[tuple[str, str]]:
    """返回 (标题路径, 正文)；长段落按空行分组，不截断单段代码。"""
    sections: list[tuple[str, list[str]]] = []
    headings: list[tuple[int, str]] = []
    current_path = ""
    lines: list[str] = []
    fence: str | None = None
    for line in content.splitlines():
        stripped = line.lstrip()
        if fence:
            lines.append(line)
            if stripped.startswith(fence):
                fence = None
            continue
        if stripped.startswith(("```", "~~~")):
            fence = stripped[:3]
            lines.append(line)
            continue
        match = HEADING_RE.match(line)
        if match:
            if lines:
                sections.append((current_path, lines))
            level = len(match.group(1))
            heading = match.group(2).strip()
            heading = HEADING_EMPHASIS_RE.sub(r"\2", heading)
            headings = [
                (heading_level, title) for heading_level, title in headings if heading_level < level
            ]
            headings.append((level, heading))
            current_path = " / ".join(title for _, title in headings)
            lines = []
        else:
            lines.append(line)
    if lines:
        sections.append((current_path, lines))

    chunks: list[tuple[str, str]] = []
    for path, section_lines in sections:
        paragraphs = re.split(r"\n\s*\n", "\n".join(section_lines).strip())
        buffer = ""
        for paragraph in paragraphs:
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            for piece in _split_long_paragraph(paragraph):
                if buffer and len(buffer) + len(piece) + 2 > MAX_CHUNK_CHARS:
                    chunks.append((path, buffer))
                    buffer = ""
                buffer = f"{buffer}\n\n{piece}" if buffer else piece
        if buffer:
            chunks.append((path, buffer))
    return chunks
