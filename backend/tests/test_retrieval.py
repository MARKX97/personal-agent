from unittest.mock import MagicMock, patch

import pytest

from knowledge_assistant.ai.retrieval.citations import format_evidence, validate_citations
from knowledge_assistant.ai.retrieval.search import RetrievedChunk, search_chunks


def _chunk(chunk_id: int = 10) -> RetrievedChunk:
    return RetrievedChunk(chunk_id, "React", "react.md", "Hooks", "useEffect", 0.1)


def test_format_evidence_assigns_local_citation_numbers() -> None:
    evidence = format_evidence([_chunk(), _chunk(11)])
    assert evidence.startswith("[1] 来源：React / Hooks")
    assert "[2] 来源：React / Hooks" in evidence


def test_validate_citations_accepts_only_retrieved_evidence() -> None:
    assert validate_citations("结论 [1]，补充 [2]", 2) == [1, 2]


@pytest.mark.parametrize("answer", ["结论 [0]", "结论 [3]", "没有引用"])
def test_validate_citations_rejects_missing_or_fabricated_ids(answer: str) -> None:
    with pytest.raises(ValueError):
        validate_citations(answer, 2)


def test_search_chunks_embeds_question_and_queries_vector_store() -> None:
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [(10, "React", "react.md", "Hooks", "useEffect", 0.1)]
    with patch(
        "knowledge_assistant.ai.retrieval.search.embed_texts", return_value=[[0.1, 0.2]]
    ) as embed:
        result = search_chunks(conn, "effect hook", "key", "url", "model", 2, 3)
    embed.assert_called_once_with(["effect hook"], "key", "url", "model", 2)
    assert result == [_chunk()]
    assert cursor.execute.call_args.args[1] == ("[0.1,0.2]", "model", 2, "[0.1,0.2]", 3)
