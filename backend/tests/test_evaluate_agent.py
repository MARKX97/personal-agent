from knowledge_assistant.ai.agent.evaluation import build_report


def test_unanswerable_only_report_has_zero_answerable_rate() -> None:
    dataset = {"_meta": {"name": "retrieval_v1", "version": "1.0.0"}}

    report = build_report(
        dataset,
        [{"id": "q25", "type": "无答案", "hit": False, "abstained": True}],
    )

    assert report["overall"] == {"hits": 0, "total": 0, "rate": 0}
    assert report["unanswerable"] == {"abstained": 1, "total": 1}
