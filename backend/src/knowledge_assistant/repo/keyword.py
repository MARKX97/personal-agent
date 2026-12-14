"""关键词检索：用 BM25 索引按查询词查找 chunk。"""

from dataclasses import dataclass
from typing import Any

import psycopg

from knowledge_assistant.repo.schema import KEYWORD_TOKENIZER


@dataclass(frozen=True)
class KeywordHit:
    chunk_id: int
    score: float


def tokenize_keyword_query(conn: psycopg.Connection[Any], text: str) -> list[str]:
    """用与建索引相同的分词器切开查询词，返回原始词元（可能含空白和标点）。"""
    with conn.cursor() as cur:
        cur.execute(f"SELECT %s::pdb.{KEYWORD_TOKENIZER}::text[]", (text,))
        row = cur.fetchone()
    return list(row[0]) if row else []


def search_chunks_by_keyword(
    conn: psycopg.Connection[Any], query: str, limit: int
) -> list[KeywordHit]:
    """按 BM25 得分返回含有查询词的 chunk，得分高的在前。"""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.chunk_id, paradedb.score(c.ctid) FROM chunks c "
            "WHERE content @@@ %s ORDER BY 2 DESC LIMIT %s",
            (query, limit),
        )
        return [KeywordHit(row[0], float(row[1])) for row in cur.fetchall()]
