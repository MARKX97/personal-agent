"""应用配置：全部来自环境变量或 backend/.env 文件，不写死在代码里。"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """运行应用所需的配置。字段名对应同名环境变量。"""

    database_url: str
    log_level: str = "INFO"
    embedding_api_key: str = ""
    embedding_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    embedding_model: str = "text-embedding-v4"
    embedding_dimensions: int = 1024
    ocr_languages: str = "chi_sim+eng"
    chat_api_key: str = ""
    chat_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    chat_model: str = "qwen3.8-flash"
    retrieval_top_k: int = 5
    # 混合检索：向量、关键词两路各取多少条参与 RRF 融合
    retrieval_candidate_pool: int = 20
    rrf_k: int = 60
    # M6 上下文预算：每次调用模型时输入上下文的 token 上限；超预算时把最早的证据截短为正文前若干字符
    context_token_budget: int = Field(default=16000, ge=1)
    evidence_keep_chars: int = Field(default=200, ge=0)
    # M6 成本统计：单价为人民币元/百万 token，按阿里云百炼 2026-12-15 的标价填写
    chat_input_price_per_m_tokens: float = Field(default=0.8, ge=0)
    chat_cached_input_price_per_m_tokens: float = Field(default=0.1, ge=0)
    chat_output_price_per_m_tokens: float = Field(default=2.7, ge=0)
    embedding_price_per_m_tokens: float = Field(default=0.5, ge=0)
    # 模型和 embedding 接口的单次请求最多等待多少秒，超时按请求失败处理
    request_timeout_seconds: float = Field(default=60, gt=0)
    # M8 本地写操作：Agent 专用笔记目录（D-038）。相对路径按仓库根目录解析；
    # 容器部署时由 compose 显式设为 /app/agent_notes 并挂载数据卷
    agent_notes_dir: str = "agent_notes"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )
