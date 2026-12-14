import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "evaluate_retrieval.py"
SPEC = importlib.util.spec_from_file_location("evaluate_retrieval", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_build_report_summarizes_hits_misses_and_unanswerable_docs() -> None:
    dataset = {
        "_meta": {"name": "retrieval_v1", "version": "1.0.0"},
        "questions": [
            {"id": "q1", "type": "直述", "expected_docs": ["JS"]},
            {"id": "q2", "type": "换说法", "expected_docs": ["CSS"]},
            {"id": "q3", "type": "无答案", "expected_docs": []},
        ],
    }

    report = MODULE.build_report(dataset, {"q1": ["JS"], "q2": ["HTML"], "q3": ["JS", "HTML"]})

    assert report["overall"] == {"hits": 1, "total": 2, "rate": 0.5}
    assert report["by_type"]["直述"] == {"hits": 1, "total": 1, "rate": 1.0}
    assert report["misses"] == [
        {"id": "q2", "type": "换说法", "expected": ["CSS"], "retrieved": ["HTML"]}
    ]
    assert report["unanswerable"] == {
        "count": 1,
        "retrieved_docs": ["HTML", "JS"],
        "questions": [{"id": "q3", "docs": ["JS", "HTML"]}],
    }


def test_evaluate_reports_both_modes_and_the_merge_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    dataset = {
        "_meta": {"name": "retrieval_v1", "version": "1.1.0"},
        "questions": [
            {"id": "q1", "type": "直述", "question": "防抖", "expected_docs": ["JS"]},
            {"id": "q2", "type": "换说法", "question": "摇树", "expected_docs": ["性能优化"]},
        ],
    }
    settings = MagicMock(retrieval_candidate_pool=20, rrf_k=60)
    monkeypatch.setattr(MODULE, "Settings", lambda: settings)
    monkeypatch.setattr(MODULE, "EVAL_PATH", MagicMock(read_text=lambda **_: json.dumps(dataset)))
    monkeypatch.setattr(MODULE.json, "loads", json.loads)
    seen: list[bool] = []

    def fake_search(
        conn: object,
        question: str,
        *args: object,
        hybrid: bool = True,
        question_vector: object = None,
    ) -> list[MagicMock]:
        seen.append(hybrid)
        assert question_vector == [0.1, 0.2]
        docs = (
            ["JS", "Webpack优化"]
            if question == "防抖"
            else (["性能优化"] if hybrid else ["Webpack优化"])
        )
        return [MagicMock(source_path=f"{doc}.md") for doc in docs]

    monkeypatch.setattr(MODULE, "search_chunks", fake_search)
    embed = MagicMock(return_value=[0.1, 0.2])
    monkeypatch.setattr(MODULE, "embed_question", embed)
    conn = MagicMock()
    conn.__enter__.return_value = conn
    monkeypatch.setattr(MODULE.psycopg, "connect", lambda _: conn)

    report = MODULE.evaluate()

    assert seen == [False, True, False, True]
    # 两道题各只算一次向量，两种模式共用
    assert embed.call_count == 2
    assert report["vector"]["overall"] == {"hits": 1, "total": 2, "rate": 0.5}
    assert report["hybrid"]["overall"] == {"hits": 2, "total": 2, "rate": 1.0}
    assert report["gate"] == {
        "rule": "M5：混合检索的命中数高于 M3 基线（向量检索）才合并",
        "vector_hits": 1,
        "hybrid_hits": 2,
        "passed": True,
    }
