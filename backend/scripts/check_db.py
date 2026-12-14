"""数据库连通性检查，供 `make smoke` 调用。

退出码 0 表示数据库可用、pgvector 已启用、BM25 关键词索引已建立且 agent_runs 表已就绪，
1 表示未全部满足。
"""

import sys

from knowledge_assistant.config import Settings
from knowledge_assistant.repo.db import check_database
from knowledge_assistant.repo.runs import check_runs_table


def main() -> int:
    status = check_database(Settings().database_url)
    if not status.ok:
        print(
            "unavailable: "
            f"数据库已连接={status.database_connected}，pgvector 已启用={status.pgvector_enabled}"
        )
        return 1
    if not status.keyword_search_enabled:
        print("incomplete: 数据库可用，pgvector 已启用；BM25 关键词索引未建立，请运行 make ingest")
        return 1
    if not check_runs_table(Settings().database_url):
        print("incomplete: 数据库可用；agent_runs 运行记录表未能创建")
        return 1
    print("ok: 数据库可用，pgvector 已启用，BM25 关键词索引已建立，agent_runs 表已就绪")
    return 0


if __name__ == "__main__":
    sys.exit(main())
