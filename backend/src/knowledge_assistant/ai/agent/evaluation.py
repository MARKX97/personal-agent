"""Aggregation helpers for the Agent evaluation report."""

from typing import Any


def build_report(dataset: dict[str, Any], reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate answerable hit rate and unanswerable abstention results."""
    answerable = [item for item in reports if item["type"] != "无答案"]
    unanswerable = [item for item in reports if item["type"] == "无答案"]
    hits = sum(item["hit"] for item in answerable)
    return {
        "dataset": dataset["_meta"]["name"],
        "version": dataset["_meta"]["version"],
        "overall": {
            "hits": hits,
            "total": len(answerable),
            "rate": hits / len(answerable) if answerable else 0,
        },
        "unanswerable": {
            "abstained": sum(item["abstained"] for item in unanswerable),
            "total": len(unanswerable),
        },
        "questions": reports,
    }
