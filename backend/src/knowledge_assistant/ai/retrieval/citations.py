"""回答引用的组装与校验。"""

import re

from knowledge_assistant.ai.retrieval.search import RetrievedChunk

CITATION_PATTERN = re.compile(r"\[(\d+)\]")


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
