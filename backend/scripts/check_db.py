"""数据库连通性检查，供 `make smoke` 调用。

退出码 0 表示数据库可用且 pgvector 已启用，1 表示不可用。
"""

import sys

from yuque_rag.config import Settings
from yuque_rag.repo.db import check_database


def main() -> int:
    status = check_database(Settings().database_url)
    if status.ok:
        print("ok: 数据库可用，pgvector 已启用")
        return 0
    print(
        "unavailable: "
        f"数据库已连接={status.database_connected}，pgvector 已启用={status.pgvector_enabled}"
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
