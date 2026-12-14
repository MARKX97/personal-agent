"""应用配置：全部来自环境变量或 backend/.env 文件，不写死在代码里。"""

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

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )
