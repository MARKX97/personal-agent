"""回答引用的组装与校验。"""

import re

from knowledge_assistant.ai.retrieval.search import RetrievedChunk

CITATION_PATTERN = re.compile(r"\[(\d+)\]")
HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
MARKDOWN_FENCE_PATTERN = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)


def build_citation_summary(title: str, heading_path: str, content: str) -> str:
    """为引用卡片提取短摘要：标题和章节作为上下文，正文取第一段解释性文字。"""
    clean_heading = HTML_TAG_PATTERN.sub("", heading_path)
    clean_heading = re.sub(r"\*{1,3}", "", clean_heading).strip(" /")
    leaf_heading = clean_heading.rsplit("/", 1)[-1].strip() if clean_heading else ""

    without_code = MARKDOWN_FENCE_PATTERN.sub("", content)
    prose_lines: list[str] = []
    for line in without_code.splitlines():
        line = re.sub(r"^\s*(?:[-+*]|\d+[.)])\s*", "", line)
        line = re.sub(r"\*{1,3}", "", line).strip()
        if line and not line.startswith(("---", "`")):
            prose_lines.append(line)
    prose = " ".join(prose_lines)
    prose = re.sub(r"\s+", " ", prose).strip()
    if len(prose) > 160:
        prose = prose[:157].rstrip() + "..."

    context = f"{title} · {leaf_heading}" if leaf_heading else title
    if prose:
        return f"{context}：{prose}"
    return f"{context}：包含代码示例或结构化片段。"


def format_evidence(chunks: list[RetrievedChunk]) -> str:
    """给检索结果编号，构造成提示词证据。"""
    return "\n\n".join(
        f"[{index}] 来源：{chunk.title} / {chunk.heading_path}\n"
        f"路径：{chunk.source_path}\n内容：{chunk.content}"
        for index, chunk in enumerate(chunks, start=1)
    )


def validate_citations(answer: str, evidence_count: int) -> list[int]:
    """拒绝未检索到的引用编号；没有引用也视为无效回答。"""
    citations = [int(value) for value in CITATION_PATTERN.findall(answer)]
    if not citations:
        raise ValueError("回答缺少证据引用")
    invalid = sorted(set(citations) - set(range(1, evidence_count + 1)))
    if invalid:
        raise ValueError(f"回答包含无效引用编号: {invalid}")
    return citations


def select_answer_citations(
    answer: str, citations: list[RetrievedChunk]
) -> tuple[str, list[RetrievedChunk]]:
    """只保留回答实际引用的证据，并按首次出现顺序重编号。"""
    cited_numbers = validate_citations(answer, len(citations))
    unique_numbers: list[int] = list(dict.fromkeys(cited_numbers))
    remap = {old: new for new, old in enumerate(unique_numbers, start=1)}
    remapped_answer = CITATION_PATTERN.sub(
        lambda match: f"[{remap[int(match.group(1))]}]",
        answer,
    )
    selected = [citations[number - 1] for number in unique_numbers]
    return remapped_answer, selected
