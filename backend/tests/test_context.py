"""上下文预算：token 估算与裁剪规则。"""

import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from knowledge_assistant.ai.agent import context as context_module
from knowledge_assistant.ai.agent.context import (
    estimate_messages,
    estimate_tokens,
    fit_to_budget,
    history_to_messages,
    truncate_evidence,
)

LONG_BODY = "防抖" * 300  # 600 个中文字符


def evidence(index: int, body: str = LONG_BODY) -> str:
    return f"[{index}] 来源：JS / 异步\n路径：JS.md\n内容：{body}"


def conversation(history: int = 0, tool_results: int = 2) -> list[BaseMessage]:
    messages: list[BaseMessage] = [SystemMessage(content="系统提示词")]
    for turn in range(history):
        messages.append(HumanMessage(content=f"历史问题{turn}" + "很长" * 200))
        messages.append(AIMessage(content=f"历史回答{turn}" + "也很长" * 400))
    messages.append(HumanMessage(content="当前问题", id="current-question"))
    for index in range(tool_results):
        messages.append(
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_notes",
                        "args": {"query": "q"},
                        "id": f"call-{index}",
                        "type": "tool_call",
                    }
                ],
            )
        )
        messages.append(
            ToolMessage(
                content=evidence(index * 5 + 1) + "\n\n" + evidence(index * 5 + 2),
                tool_call_id=f"call-{index}",
            )
        )
    return messages


@pytest.mark.parametrize(
    ("cjk_chars", "other_chars", "real_tokens"),
    [
        # 实测三次问答的几次模型调用：中文和其他字符数，以及接口报告的真实输入 token
        (5370, 7919, 8222),
        (9042, 15850, 14205),
        (7323, 28847, 18178),
    ],
)
def test_estimate_is_upper_bound_for_real_model_inputs(
    cjk_chars: int, other_chars: int, real_tokens: int
) -> None:
    # 估算必须不低于真实值，否则裁剪后的输入可能真的超预算（这里还没算每条消息的固定开销）
    assert estimate_tokens("中" * cjk_chars + "a" * other_chars) >= real_tokens


def test_messages_within_budget_are_returned_untouched() -> None:
    messages = conversation()
    result = fit_to_budget(messages, budget=100_000, keep_chars=200)
    assert result.trimmed is False
    assert result.messages == messages


def test_truncate_evidence_keeps_numbering_header_and_leading_characters() -> None:
    truncated = truncate_evidence(evidence(1) + "\n\n" + evidence(2, body="短"), keep_chars=200)

    assert truncated.startswith("[1] 来源：JS / 异步\n路径：JS.md\n内容：")
    assert "内容已截短" in truncated
    assert "[2] 来源：JS / 异步" in truncated
    assert "[1]" not in truncated.replace("[1] 来源", "")
    # 短证据原样保留，长证据正文只剩前 200 个字符
    assert truncated.endswith("[2] 来源：JS / 异步\n路径：JS.md\n内容：短")
    assert truncated.count("内容已截短") == 1
    assert len(truncated.split("内容：")[1].split("…")[0]) == 200


def test_truncate_evidence_handles_plain_tool_output() -> None:
    assert (
        truncate_evidence("JS — JS.md\n" * 40, keep_chars=50)
        == ("JS — JS.md\n" * 40)[:50] + "…（内容已截短）"
    )
    assert truncate_evidence("短", keep_chars=50) == "短"


def test_history_is_dropped_before_evidence_is_truncated() -> None:
    messages = conversation(history=3)
    budget = estimate_messages(conversation(history=0))

    result = fit_to_budget(messages, budget=budget, keep_chars=200, history_count=6)

    assert result.trimmed is True
    assert all("历史" not in str(message.content) for message in result.messages)
    assert all("内容已截短" not in str(message.content) for message in result.messages)
    assert estimate_messages(result.messages) <= budget
    # 最早的轮次先被丢弃；丢到刚好够用时，剩下的历史保留
    assert not any("历史问题0" in str(message.content) for message in result.messages)


def test_oldest_evidence_is_truncated_first_and_numbering_is_unchanged() -> None:
    messages = conversation(tool_results=3)
    full_budget = estimate_messages(messages)
    # 预算设为"截短第一条工具返回后"的大小：只应动最早的一条
    first_truncated = list(messages)
    first_truncated[3] = ToolMessage(
        content=truncate_evidence(str(messages[3].content), 200), tool_call_id="call-0"
    )
    budget = estimate_messages(first_truncated)

    result = fit_to_budget(messages, budget=budget, keep_chars=200, history_count=0)

    assert estimate_messages(result.messages) <= budget
    contents = [
        str(message.content) for message in result.messages if isinstance(message, ToolMessage)
    ]
    assert "内容已截短" in contents[0]
    assert "内容已截短" not in contents[1]
    assert "内容已截短" not in contents[2]
    # 编号不变，后面的证据仍完整
    assert contents[0].startswith("[1] 来源：JS / 异步\n路径：JS.md\n内容：")
    assert "[11] 来源" in contents[2] and LONG_BODY in contents[2]
    assert full_budget > budget


def test_system_prompt_and_current_question_are_never_trimmed() -> None:
    messages = conversation(history=2, tool_results=2)
    question = next(message for message in messages if message.id == "current-question")
    budget = estimate_messages([messages[0], question, messages[-2], messages[-1]]) + 10

    result = fit_to_budget(messages, budget=budget, keep_chars=0, history_count=4)

    assert result.messages[0] == messages[0]
    assert question in result.messages
    assert str(question.content) == "当前问题"
    assert estimate_messages(result.messages) <= budget


def test_raises_when_even_headers_exceed_budget() -> None:
    messages = conversation(tool_results=2)
    with pytest.raises(ValueError, match="超出上下文预算"):
        fit_to_budget(messages, budget=700, keep_chars=10)


def test_history_to_messages_pairs_questions_and_answers_with_ids() -> None:
    messages = history_to_messages([{"question": "问", "answer": "答"}])

    assert [type(message) for message in messages] == [HumanMessage, AIMessage]
    assert messages[0].content == "问"
    assert messages[1].content == "答"
    assert messages[0].id == "history-0-question"
    assert messages[1].id == "history-0-answer"


def test_truncate_evidence_with_zero_keep_chars_removes_the_body() -> None:
    content = "[1] 来源：JS\n路径：JS.md > 异步\n内容：" + "正文" * 300

    result = truncate_evidence(content, 0)

    assert "正文" not in result
    assert result.startswith("[1] 来源：JS\n路径：JS.md > 异步\n内容：")
    assert "内容已截短" in result


def test_long_history_is_dropped_in_one_pass_without_re_estimating_every_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history = history_to_messages(
        [{"question": "问" * 4000, "answer": "答" * 16000} for _ in range(50)]
    )
    messages = [SystemMessage("系统提示词"), *history, HumanMessage("当前问题")]
    calls = 0
    real_estimate = estimate_messages

    def counting_estimate(items: list[BaseMessage]) -> int:
        nonlocal calls
        calls += 1
        return real_estimate(items)

    monkeypatch.setattr(context_module, "estimate_messages", counting_estimate)

    result = context_module.fit_to_budget(messages, 16000, 200, len(history))

    assert result.trimmed is True
    assert real_estimate(result.messages) <= 16000
    # 一次判断是否超预算、一次算出要丢几轮、丢完后各检查一次，估算次数不随历史轮数增长
    assert calls <= 6
