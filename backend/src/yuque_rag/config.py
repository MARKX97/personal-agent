"""应用配置：全部来自环境变量或 backend/.env 文件，不写死在代码里。"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """运行应用所需的配置。字段名对应同名环境变量。"""

    database_url: str
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )
