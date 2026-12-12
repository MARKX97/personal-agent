"""健康检查相关的领域类型。"""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class HealthStatus:
    """数据库连通性检查结果。"""

    database_connected: bool
    pgvector_enabled: bool

    @property
    def ok(self) -> bool:
        return self.database_connected and self.pgvector_enabled


type HealthChecker = Callable[[], HealthStatus]
