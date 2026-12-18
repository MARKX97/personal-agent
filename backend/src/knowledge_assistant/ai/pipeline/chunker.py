"""按 Markdown 结构元素切块。"""

import re
from collections.abc import Iterable

from unstructured.chunking.basic import chunk_elements
from unstructured.documents.elements import CodeSnippet, Element
from unstructured.partition.md import partition_md

TARGET_CHUNK_CHARS = 1200
MAX_CHUNK_CHARS = 2400
CHUNKER_VERSION = 3
HEADING_EMPHASIS_RE = re.compile(r"^(\*{1,2}|_{1,2})(.+?)\1$")
FENCE_OPEN_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")


def _private_use_chars(content: str) -> Iterable[str]:
    for first, last in ((0xE000, 0xF8FF), (0xF0000, 0xFFFFD), (0x100000, 0x10FFFD)):
        for codepoint in range(first, last + 1):
            char = chr(codepoint)
            if char not in content:
                yield char


def _protect_code_whitespace(content: str) -> tuple[str, dict[int, str]]:
    whitespace = sorted({char for char in content if char.isspace()})
    tokens = iter(_private_use_chars(content))
    substitutions: dict[int, str] = {}
    restoration: dict[int, str] = {}
    for char in whitespace:
        token = next(tokens, None)
        if token is None:
            raise ValueError("无法为代码空白字符分配无冲突的切块占位符")
        substitutions[ord(char)] = token
        restoration[ord(token)] = char
    return content.translate(substitutions), restoration


def _normalized_code(content: str) -> str:
    return "\n".join(line.strip() for line in content.splitlines()).strip()


def _fenced_code_blocks(content: str) -> list[tuple[str, str]]:
    blocks: list[tuple[str, str]] = []
    fence_char: str | None = None
    fence_length = 0
    language = ""
    code_lines: list[str] = []
    for line in content.splitlines():
        stripped = line.lstrip()
        if fence_char:
            marker_length = len(stripped) - len(stripped.lstrip(fence_char))
            if marker_length >= fence_length and not stripped[marker_length:].strip():
                blocks.append((language, "\n".join(code_lines)))
                fence_char = None
                code_lines = []
            else:
                code_lines.append(line)
            continue
        match = FENCE_OPEN_RE.match(stripped)
        if not match:
            continue
        marker, info = match.groups()
        if marker.startswith("`") and "`" in info:
            continue
        fence_char = marker[0]
        fence_length = len(marker)
        language_candidate = info.strip().split(maxsplit=1)[0] if info.strip() else ""
        language = (
            language_candidate
            if re.fullmatch(r"[A-Za-z0-9_+./#-]{1,40}", language_candidate)
            else ""
        )
    if fence_char:
        blocks.append((language, "\n".join(code_lines)))
    return blocks


def _code_fence(content: str) -> str:
    longest_run = max((len(run) for run in re.findall(r"`+", content)), default=0)
    return "`" * max(3, longest_run + 1)


def _chunk_code(element: Element, language: str) -> list[str]:
    content = str(element)
    if not content:
        return []
    fence = _code_fence(content)
    overhead = 2 * len(fence) + len(language) + 2
    max_payload = MAX_CHUNK_CHARS - overhead
    target_payload = max(1, TARGET_CHUNK_CHARS - overhead)
    protected_content, restoration = _protect_code_whitespace(content)
    chunks = chunk_elements(
        [CodeSnippet(text=protected_content)],
        max_characters=max_payload,
        new_after_n_chars=target_payload,
    )
    return [f"{fence}{language}\n{str(chunk).translate(restoration)}\n{fence}" for chunk in chunks]


def _chunk_text_elements(elements: Iterable[Element]) -> list[str]:
    return [
        text
        for chunk in chunk_elements(
            list(elements),
            max_characters=MAX_CHUNK_CHARS,
            new_after_n_chars=TARGET_CHUNK_CHARS,
        )
        if (text := str(chunk).strip())
    ]


def _combine_chunks(chunks: Iterable[tuple[str, int | None]]) -> list[tuple[str, int | None]]:
    combined: list[tuple[str, int | None]] = []
    buffer = ""
    for chunk, code_block_index in chunks:
        if code_block_index is not None:
            if buffer:
                combined.append((buffer, None))
                buffer = ""
            combined.append((chunk, code_block_index))
            continue
        if buffer and len(buffer) + len(chunk) + 2 <= MAX_CHUNK_CHARS:
            buffer = f"{buffer}\n\n{chunk}"
            continue
        if buffer:
            combined.append((buffer, None))
        buffer = chunk
    if buffer:
        combined.append((buffer, None))
    return combined


def chunk_markdown(content: str) -> list[tuple[str, str, int | None]]:
    """返回 (标题路径, 正文, 代码块编号)，保留代码块分组并按 Markdown 元素切分。"""
    elements = partition_md(text=content)
    headings: list[tuple[int, str]] = []
    current_path = ""
    section_elements: list[Element] = []
    sections: list[tuple[str, list[Element]]] = []

    def finish_section() -> None:
        if section_elements:
            sections.append((current_path, section_elements.copy()))
            section_elements.clear()

    for element in elements:
        if element.category != "Title":
            section_elements.append(element)
            continue
        finish_section()
        depth = element.metadata.category_depth
        level = depth if depth is not None else (headings[-1][0] + 1 if headings else 1)
        heading = HEADING_EMPHASIS_RE.sub(r"\2", str(element).strip())
        headings = [
            (heading_level, title) for heading_level, title in headings if heading_level < level
        ]
        headings.append((level, heading))
        current_path = " / ".join(title for _, title in headings)
    finish_section()

    languages_by_code: dict[str, list[str]] = {}
    for language, code in _fenced_code_blocks(content):
        languages_by_code.setdefault(_normalized_code(code), []).append(language)
    language_offsets: dict[str, int] = {}

    chunks: list[tuple[str, str, int | None]] = []
    next_code_block_index = 0
    for path, section in sections:
        text_elements: list[Element] = []
        section_chunks: list[tuple[str, int | None]] = []
        for element in section:
            if element.category != "CodeSnippet":
                text_elements.append(element)
                continue
            section_chunks.extend((text, None) for text in _chunk_text_elements(text_elements))
            text_elements.clear()
            code_key = _normalized_code(str(element))
            matching_languages = languages_by_code.get(code_key, [])
            language_offset = language_offsets.get(code_key, 0)
            language = (
                matching_languages[language_offset]
                if language_offset < len(matching_languages)
                else ""
            )
            language_offsets[code_key] = language_offset + 1
            section_chunks.extend(
                (text, next_code_block_index) for text in _chunk_code(element, language)
            )
            next_code_block_index += 1
        section_chunks.extend((text, None) for text in _chunk_text_elements(text_elements))
        chunks.extend(
            (path, text, code_block_index)
            for text, code_block_index in _combine_chunks(section_chunks)
        )
    return chunks
