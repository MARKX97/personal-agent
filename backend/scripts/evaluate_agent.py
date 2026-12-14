"""Run the M4 Agent against the retrieval evaluation set."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from knowledge_assistant.ai.agent.evaluation import build_report
from knowledge_assistant.ai.agent.service import ask_agent, signals_abstention
from knowledge_assistant.config import Settings

EVAL_PATH = Path(__file__).resolve().parents[1] / "evals" / "retrieval_v1.json"


def evaluate(unanswerable_only: bool = False, question_id: str | None = None) -> dict[str, Any]:
    """Evaluate documents retrieved by the Agent and abstention on unanswerable questions."""
    settings = Settings()
    dataset = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    reports: list[dict[str, Any]] = []
    questions = dataset["questions"]
    if unanswerable_only:
        questions = [item for item in questions if item["type"] == "无答案"]
    if question_id:
        questions = [item for item in questions if item["id"] == question_id]
        if not questions:
            raise ValueError(f"Unknown evaluation question id: {question_id}")
    for item in questions:
        print(f"Agent evaluation {item['id']}...", file=sys.stderr, flush=True)
        try:
            result = ask_agent(settings, item["question"])
        except Exception as exc:
            raise RuntimeError(f"Agent evaluation stopped at {item['id']}: {exc}") from exc
        docs = list(dict.fromkeys(Path(c.source_path).stem for c in result["citations"]))
        abstained = signals_abstention(result["answer"])
        reports.append(
            {
                "id": item["id"],
                "type": item["type"],
                "expected": item["expected_docs"],
                "retrieved": docs,
                "hit": bool(set(docs) & set(item["expected_docs"])),
                "abstained": abstained,
                "tool_calls": result["tool_calls"],
                "answer_excerpt": result["answer"][:240],
            }
        )
        print(
            f"Agent evaluation {item['id']}: retrieved={docs}, abstained={abstained}",
            file=sys.stderr,
            flush=True,
        )
    return build_report(dataset, reports)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--unanswerable-only", action="store_true")
    parser.add_argument("--question-id")
    args = parser.parse_args()
    try:
        report = evaluate(args.unanswerable_only, args.question_id)
    except RuntimeError as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
