"""成本统计：按接口返回的用量和配置的单价计算费用。"""

import pytest
from langchain_core.messages import AIMessage

from knowledge_assistant.config import Settings
from knowledge_assistant.observability.cost import TokenUsage


def usage_message(input_tokens: int, cached: int, output_tokens: int) -> AIMessage:
    return AIMessage(
        content="回答",
        usage_metadata={
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "input_token_details": {"cache_read": cached},
        },
    )


def test_usage_sums_model_calls_and_tracks_largest_input() -> None:
    usage = TokenUsage()
    usage.add_model_call(usage_message(1000, 400, 50))
    usage.add_model_call(usage_message(3000, 1000, 200))
    usage.add_embedding_tokens(30)

    assert usage.input_tokens == 4000
    assert usage.cached_input_tokens == 1400
    assert usage.output_tokens == 250
    assert usage.embedding_tokens == 30
    assert usage.total_tokens == 4280
    assert usage.max_input_tokens == 3000


def test_cost_uses_cached_price_for_cached_input() -> None:
    # 1,000,000 输入中 400,000 缓存命中，100,000 输出，1,000,000 embedding
    usage = TokenUsage(
        input_tokens=1_000_000,
        cached_input_tokens=400_000,
        output_tokens=100_000,
        embedding_tokens=1_000_000,
    )
    settings = Settings(database_url="postgresql://localhost/test")

    # 600,000 × 0.8 + 400,000 × 0.1 + 100,000 × 2.7 + 1,000,000 × 0.5，单位：元
    assert usage.cost(settings) == pytest.approx(0.48 + 0.04 + 0.27 + 0.5)


def test_messages_without_usage_are_ignored() -> None:
    usage = TokenUsage()
    usage.add_model_call(AIMessage(content="没有用量信息"))
    assert usage.as_dict() == {
        "input_tokens": 0,
        "cached_input_tokens": 0,
        "output_tokens": 0,
        "embedding_tokens": 0,
        "total_tokens": 0,
    }
