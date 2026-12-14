"""成本统计：一次运行的 token 用量，以及按单价折算的费用。"""

from langchain_core.messages import AIMessage

from knowledge_assistant.config import Settings

TOKENS_PER_MILLION = 1_000_000


class TokenUsage:
    """一次问答的 token 用量。输入分为缓存命中和未命中两部分，二者单价不同。"""

    def __init__(
        self,
        input_tokens: int = 0,
        cached_input_tokens: int = 0,
        output_tokens: int = 0,
        embedding_tokens: int = 0,
    ) -> None:
        self.input_tokens = input_tokens
        self.cached_input_tokens = cached_input_tokens
        self.output_tokens = output_tokens
        self.embedding_tokens = embedding_tokens
        # 单次模型调用中最大的输入 token 数（接口返回的真实值）
        self.max_input_tokens = 0

    def add_model_call(self, message: AIMessage) -> None:
        """累加一次模型调用报告的用量（来自接口返回的 usage_metadata）。"""
        usage = message.usage_metadata
        if not usage:
            return
        input_tokens = int(usage.get("input_tokens", 0))
        self.input_tokens += input_tokens
        self.max_input_tokens = max(self.max_input_tokens, input_tokens)
        self.output_tokens += int(usage.get("output_tokens", 0))
        self.cached_input_tokens += int(usage.get("input_token_details", {}).get("cache_read", 0))

    @property
    def total_tokens(self) -> int:
        """输入、输出和 embedding 的 token 总数。"""
        return self.input_tokens + self.output_tokens + self.embedding_tokens

    def cost(self, settings: Settings) -> float:
        """按配置的单价折算费用，单位为人民币元，保留 6 位小数。"""
        chat_cost = (
            (self.input_tokens - self.cached_input_tokens) * settings.chat_input_price_per_m_tokens
            + self.cached_input_tokens * settings.chat_cached_input_price_per_m_tokens
            + self.output_tokens * settings.chat_output_price_per_m_tokens
        ) / TOKENS_PER_MILLION
        embedding_cost = (
            self.embedding_tokens * settings.embedding_price_per_m_tokens / TOKENS_PER_MILLION
        )
        return round(chat_cost + embedding_cost, 6)

    def as_dict(self) -> dict[str, int | float]:
        return {
            "input_tokens": self.input_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "output_tokens": self.output_tokens,
            "embedding_tokens": self.embedding_tokens,
            "total_tokens": self.total_tokens,
        }

    def add_embedding_tokens(self, tokens: int) -> None:
        """累加一次检索的 embedding 输入 token 数。"""
        self.embedding_tokens += tokens
