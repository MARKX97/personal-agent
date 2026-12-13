import importlib.util
from pathlib import Path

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
