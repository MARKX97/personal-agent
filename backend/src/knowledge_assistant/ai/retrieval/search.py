"""向量检索服务。"""

from dataclasses import dataclass
from typing import Any

import psycopg

from knowledge_assistant.ai.pipeline.embedder import embed_texts


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int
    title: str
    source_path: str
    heading_path: str
    content: str
    distance: float


def search_chunks(
    conn: psycopg.Connection[Any],
    question: str,
    api_key: str,
    base_url: str,
    model: str,
    dimensions: int,
    top_k: int,
) -> list[RetrievedChunk]:
    """将问题向量化，并按余弦距离返回最相关的 chunk。"""
    if not question.strip():
        raise ValueError("问题不能为空")
    if top_k < 1:
        raise ValueError("top_k 必须大于 0")
    vector = embed_texts([question], api_key, base_url, model, dimensions)[0]
    vector_literal = "[" + ",".join(str(value) for value in vector) + "]"
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.chunk_id, d.title, d.source_path, c.heading_path, c.content, "
            "c.embedding <=> %s::vector AS distance "
            "FROM chunks c JOIN documents d ON d.doc_id = c.doc_id "
            "WHERE d.embedding_model = %s AND d.embedding_dimensions = %s "
            "ORDER BY c.embedding <=> %s::vector LIMIT %s",
            (vector_literal, model, dimensions, vector_literal, top_k),
        )
        return [RetrievedChunk(*row) for row in cur.fetchall()]
