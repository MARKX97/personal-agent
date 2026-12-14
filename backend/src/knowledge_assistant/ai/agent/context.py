"""上下文预算：估算一段内容占多少 token，超出预算时按规则裁剪。

本地没有对话模型的分词器，这里用字符数估算。常数是与接口返回的真实 token 对照后定的：
估算值比真实值高 12%–17%，宁可高估，保证裁剪后的输入不会真的超预算。
"""

import re
from dataclasses import dataclass

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

# 码位大于这个值的字符按中文计（覆盖 CJK 统一表意文字及扩展区、中文标点）
CJK_CODEPOINT_THRESHOLD = 0x2E7F
CJK_TOKENS_PER_CHAR = 0.85
OTHER_TOKENS_PER_CHAR = 0.47
TOKENS_PER_MESSAGE = 30
# 系统提示词和工具定义的固定开销
FIXED_OVERHEAD_TOKENS = 650  # 系统提示词约 230，其余是三个工具的定义
TRUNCATED_MARK = "…（内容已截短）"
OMITTED_MARK = "（内容已省略，需要时请重新检索）"
# 每条证据的开头：编号、来源；随后一行是路径，再一行以"内容："开始正文
EVIDENCE_HEADER_PATTERN = re.compile(r"(?m)^\[\d+\] 来源：")
EVIDENCE_CONTENT_PREFIX = "\n内容："


def estimate_tokens(text: str) -> int:
    """估算一段文字的 token 数。"""
    cjk = sum(1 for char in text if ord(char) > CJK_CODEPOINT_THRESHOLD)
    other = len(text) - cjk
    return int(CJK_TOKENS_PER_CHAR * cjk + OTHER_TOKENS_PER_CHAR * other)


def estimate_messages(messages: list[BaseMessage]) -> int:
    """估算一次模型调用的输入 token 数：各条消息的内容，加上每条消息和固定开销。"""
    # 系统提示词和工具定义的开销已计入 FIXED_OVERHEAD_TOKENS，这里只累加其余消息的内容
    content = sum(estimate_tokens(str(message.content)) for message in messages[1:])
    return content + TOKENS_PER_MESSAGE * len(messages) + FIXED_OVERHEAD_TOKENS


def _evidence_blocks(content: str) -> list[tuple[int, int]]:
    """返回每条证据在内容中的起止位置。"""
    starts = [match.start() for match in EVIDENCE_HEADER_PATTERN.finditer(content)]
    return [
        (start, starts[index + 1] if index + 1 < len(starts) else len(content))
        for index, start in enumerate(starts)
    ]


def truncate_evidence(content: str, keep_chars: int) -> str:
    """把一段工具返回的证据截短：每条保留编号、来源、路径和正文前 keep_chars 个字符。

    编号不变，所以回答里的引用 [n] 仍然对应原来的证据。不是证据格式的内容
    （例如文档标题列表）直接保留前 keep_chars 个字符。
    """
    blocks = _evidence_blocks(content)
    if not blocks:
        return content[:keep_chars] + TRUNCATED_MARK if len(content) > keep_chars else content
    pieces: list[str] = []
    for start, end in blocks:
        block = content[start:end]
        split_at = block.find(EVIDENCE_CONTENT_PREFIX)
        if split_at == -1:
            pieces.append(block)
            continue
        head = block[: split_at + len(EVIDENCE_CONTENT_PREFIX)]
        body = block[split_at + len(EVIDENCE_CONTENT_PREFIX) :].rstrip("\n")
        if len(body) > keep_chars:
            body = body[:keep_chars] + TRUNCATED_MARK
        pieces.append(head + body + "\n\n")
    return "".join(pieces).rstrip("\n")


def _strip_evidence_body(content: str) -> str:
    """只保留每条证据的编号、来源和路径，去掉正文。"""
    blocks = _evidence_blocks(content)
    if not blocks:
        return OMITTED_MARK
    pieces: list[str] = []
    for start, end in blocks:
        block = content[start:end]
        split_at = block.find(EVIDENCE_CONTENT_PREFIX)
        pieces.append(block.rstrip("\n") if split_at == -1 else block[:split_at])
    return "\n\n".join(pieces)


@dataclass(frozen=True)
class TrimResult:
    """裁剪的结果。messages 是交给模型的版本；trimmed 表示是否发生过裁剪。"""

    messages: list[BaseMessage]
    trimmed: bool


def fit_to_budget(
    messages: list[BaseMessage],
    budget: int,
    keep_chars: int,
    history_count: int = 0,
) -> TrimResult:
    """把一次模型调用的输入裁剪到预算以内。

    第 0 条是系统提示词，最后一条人类消息是当前问题，二者始终完整保留。
    messages[1 : 1 + history_count] 是之前轮次的问答，按一问一答成对排列。
    超出预算时依次执行：
      1. 丢弃最早的历史轮次；
      2. 把最早的工具返回内容截短（每条证据保留开头 keep_chars 个字符），一条不够就继续下一条；
      3. 仍有超出时，把所有工具返回内容只留编号、来源和路径。
    三步做完仍超预算时抛出 ValueError。
    """
    if estimate_messages(messages) <= budget:
        return TrimResult(messages, False)
    working = list(messages)
    # 第 1 步：丢弃最早的对话历史。先算出要丢几轮，再一次性删除，
    # 不必每丢一轮就把剩下的内容重新估算一遍（历史很长时会很慢）
    remaining_history = history_count
    if remaining_history > 0:
        excess = estimate_messages(working) - budget
        turns_to_drop = 0
        while excess > 0 and turns_to_drop < remaining_history // 2:
            turn_start = 1 + 2 * turns_to_drop
            excess -= (
                2 * TOKENS_PER_MESSAGE
                + estimate_tokens(str(working[turn_start].content))
                + estimate_tokens(str(working[turn_start + 1].content))
            )
            turns_to_drop += 1
        del working[1 : 1 + 2 * turns_to_drop]
    tool_positions = [i for i, message in enumerate(working) if isinstance(message, ToolMessage)]
    for position in tool_positions:
        if estimate_messages(working) <= budget:
            break
        message = working[position]
        assert isinstance(message, ToolMessage)
        working[position] = ToolMessage(
            content=truncate_evidence(str(message.content), keep_chars),
            tool_call_id=message.tool_call_id,
            name=message.name,
        )
    if estimate_messages(working) > budget:
        for position in tool_positions:
            message = working[position]
            assert isinstance(message, ToolMessage)
            working[position] = ToolMessage(
                content=_strip_evidence_body(str(message.content)),
                tool_call_id=message.tool_call_id,
                name=message.name,
            )
    if estimate_messages(working) > budget:
        raise ValueError(f"当前问题和工具返回的标题超出上下文预算 {budget} token，无法继续")
    return TrimResult(working, True)


CURRENT_QUESTION_ID = "current-question"


def history_to_messages(history: list[dict[str, str]]) -> list[BaseMessage]:
    """把之前轮次的问答转成消息列表，顺序为最早在前。

    每条消息带固定的 id，运行结束后可以据此区分"传入的历史"和"本次新产生的消息"。
    """
    messages: list[BaseMessage] = []
    for index, turn in enumerate(history):
        messages.append(HumanMessage(turn["question"], id=f"history-{index}-question"))
        messages.append(AIMessage(turn["answer"], id=f"history-{index}-answer"))
    return messages
