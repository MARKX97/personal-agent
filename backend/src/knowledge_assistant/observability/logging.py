"""日志配置。"""

import logging
import os

DEFAULT_LOG_LEVEL = "INFO"


def setup_logging() -> None:
    """按环境变量 LOG_LEVEL 配置根日志记录器；取值无效时回退到 INFO。"""
    level_name = os.environ.get("LOG_LEVEL", DEFAULT_LOG_LEVEL).upper()
    level: int | str = logging.getLevelName(level_name)
    if not isinstance(level, int):
        level = logging.getLevelName(DEFAULT_LOG_LEVEL)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
