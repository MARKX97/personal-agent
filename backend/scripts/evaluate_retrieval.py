"""Run the retrieval v1 evaluation set and print a reproducible report."""

import json
from pathlib import Path
from typing import Any

import psycopg

from knowledge_assistant.ai.retrieval.search import embed_question, search_chunks
from knowledge_assistant.config import Settings

EVAL_PATH = Path(__file__).resolve().parents[1] / "evals" / "retrieval_v1.json"
TOP_K = 5


def build_report(dataset: dict[str, Any], retrieved_docs: dict[str, list[str]]) -> dict[str, Any]:
    """Aggregate retrieved document names into the v1 evaluation report."""
    stats: dict[str, dict[str, int]] = {}
    misses: list[dict[str, Any]] = []
    unanswerable: list[dict[str, Any]] = []
    for item in dataset["questions"]:
        docs = retrieved_docs[item["id"]]
        if item["type"] == "无答案":
            unanswerable.append({"id": item["id"], "docs": docs})
            continue
        kind = item["type"]
        stats.setdefault(kind, {"hits": 0, "total": 0})
        stats[kind]["total"] += 1
        if set(docs) & set(item["expected_docs"]):
            stats[kind]["hits"] += 1
        else:
            misses.append(
                {
                    "id": item["id"],
                    "type": kind,
                    "expected": item["expected_docs"],
                    "retrieved": docs,
                }
            )
    total = sum(value["total"] for value in stats.values())
    hit_total = sum(value["hits"] for value in stats.values())
    return {
        "dataset": dataset["_meta"]["name"],
        "version": dataset["_meta"]["version"],
        "top_k": TOP_K,
        "overall": {"hits": hit_total, "total": total, "rate": hit_total / total if total else 0},
        "by_type": {
            kind: {**value, "rate": value["hits"] / value["total"]} for kind, value in stats.items()
        },
        "misses": misses,
        "unanswerable": {
            "count": len(unanswerable),
            "retrieved_docs": sorted({doc for item in unanswerable for doc in item["docs"]}),
            "questions": unanswerable,
        },
    }


def evaluate() -> dict[str, Any]:
    """Run every question twice (vector only, then hybrid) against the configured database."""
    settings = Settings()
    dataset = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    retrieved: dict[str, dict[str, list[str]]] = {"vector": {}, "hybrid": {}}
    with psycopg.connect(settings.database_url) as conn:
        for item in dataset["questions"]:
            # 两种模式用的是同一个问题的向量：只算一次，两种模式共用
            vector = embed_question(
                item["question"],
                settings.embedding_api_key,
                settings.embedding_base_url,
                settings.embedding_model,
                settings.embedding_dimensions,
                timeout=settings.request_timeout_seconds,
            )
            for mode, hybrid in (("vector", False), ("hybrid", True)):
                results = search_chunks(
                    conn,
                    item["question"],
                    settings.embedding_api_key,
                    settings.embedding_base_url,
                    settings.embedding_model,
                    settings.embedding_dimensions,
                    TOP_K,
                    settings.retrieval_candidate_pool,
                    settings.rrf_k,
                    hybrid=hybrid,
                    question_vector=vector,
                )
                docs = list(dict.fromkeys(Path(result.source_path).stem for result in results))
                retrieved[mode][item["id"]] = docs
    reports = {mode: build_report(dataset, docs) for mode, docs in retrieved.items()}
    vector_hits = reports["vector"]["overall"]["hits"]
    hybrid_hits = reports["hybrid"]["overall"]["hits"]
    return {
        **reports,
        "gate": {
            "rule": "M5：混合检索的命中数高于 M3 基线（向量检索）才合并",
            "vector_hits": vector_hits,
            "hybrid_hits": hybrid_hits,
            "passed": hybrid_hits > vector_hits,
        },
    }


def main() -> None:
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
