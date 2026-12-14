"""混合检索服务：向量检索与 BM25 关键词检索的结果用 RRF 合并。"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import psycopg

from knowledge_assistant.ai.pipeline.embedder import embed_texts
from knowledge_assistant.ai.retrieval.fusion import build_keyword_query, reciprocal_rank_fusion
from knowledge_assistant.repo.keyword import search_chunks_by_keyword, tokenize_keyword_query
from knowledge_assistant.repo.schema import KEYWORD_INDEX, has_keyword_index

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int
    title: str
    source_path: str
    heading_path: str
    content: str
    distance: float


def embed_question(
    question: str,
    api_key: str,
    base_url: str,
    model: str,
    dimensions: int,
    token_sink: Callable[[int], None] | None = None,
    timeout: float = 60,
) -> list[float]:
    """把问题转成向量。同一个问题要检索多次时可以只算一次，再传给 search_chunks 复用。"""
    vector = embed_texts(
        [question], api_key, base_url, model, dimensions, token_sink, timeout=timeout
    )[0]
    return list(vector)


def _vector_ranking(
    cur: psycopg.Cursor[Any], vector_literal: str, model: str, dimensions: int, limit: int
) -> list[int]:
    """按余弦距离返回最相近的 chunk_id，最近的在前。"""
    cur.execute(
        "SELECT c.chunk_id FROM chunks c JOIN documents d ON d.doc_id = c.doc_id "
        "WHERE d.embedding_model = %s AND d.embedding_dimensions = %s "
        "ORDER BY c.embedding <=> %s::vector LIMIT %s",
        (model, dimensions, vector_literal, limit),
    )
    return [row[0] for row in cur.fetchall()]


def _keyword_ranking(conn: psycopg.Connection[Any], question: str, limit: int) -> list[int]:
    """关键词检索：问题先用建索引时的分词器切开，再按 BM25 得分取靠前的 chunk_id。

    BM25 索引不存在时返回空列表，让调用方只用向量检索的结果；其他数据库错误照常抛出。
    """
    query = build_keyword_query(tokenize_keyword_query(conn, question))
    if not query:
        return []
    try:
        # 保存点：查询出错时只撤销这一次查询，连接还能继续用
        with conn.transaction():
            return [hit.chunk_id for hit in search_chunks_by_keyword(conn, query, limit)]
    except psycopg.Error:
        if has_keyword_index(conn):
            raise
        logger.warning(
            "BM25 关键词索引 %s 不存在，本次只用向量检索；运行 make ingest 可以重建索引",
            KEYWORD_INDEX,
        )
        return []


def search_chunks(
    conn: psycopg.Connection[Any],
    question: str,
    api_key: str,
    base_url: str,
    model: str,
    dimensions: int,
    top_k: int,
    candidate_pool: int = 20,
    rrf_k: int = 60,
    *,
    hybrid: bool = True,
    question_vector: list[float] | None = None,
    embedding_token_sink: Callable[[int], None] | None = None,
    timeout: float = 60,
) -> list[RetrievedChunk]:
    """检索与问题最相关的 chunk，返回前 top_k 条。

    混合检索（hybrid=True）时，向量检索和关键词检索各取前 candidate_pool 条，
    用 RRF 合并后取前 top_k 条；hybrid=False 时只取向量检索的前 top_k 条。
    返回的 distance 始终是该 chunk 与问题的向量距离，包括只被关键词检索检回的 chunk。
    question_vector 是问题已经算好的向量，传入后不再调用 embedding 接口。
    embedding_token_sink 用于接收 embedding 接口报告的输入 token 数（成本统计用）。
    """
    if not question.strip():
        raise ValueError("问题不能为空")
    if top_k < 1:
        raise ValueError("top_k 必须大于 0")
    if candidate_pool < 1:
        raise ValueError("candidate_pool 必须大于 0")
    if candidate_pool < top_k:
        raise ValueError("candidate_pool 不能小于 top_k，否则返回的条数会不足")
    vector = (
        question_vector
        if question_vector is not None
        else embed_question(
            question, api_key, base_url, model, dimensions, embedding_token_sink, timeout
        )
    )
    vector_literal = "[" + ",".join(str(value) for value in vector) + "]"
    with conn.cursor() as cur:
        rankings = [_vector_ranking(cur, vector_literal, model, dimensions, candidate_pool)]
        if hybrid:
            rankings.append(_keyword_ranking(conn, question, candidate_pool))
        order = reciprocal_rank_fusion(rankings, rrf_k)[:top_k]
        if not order:
            return []
        cur.execute(
            "SELECT c.chunk_id, d.title, d.source_path, c.heading_path, c.content, "
            "c.embedding <=> %s::vector AS distance "
            "FROM chunks c JOIN documents d ON d.doc_id = c.doc_id "
            "WHERE c.chunk_id = ANY(%s) AND d.embedding_model = %s "
            "AND d.embedding_dimensions = %s",
            (vector_literal, order, model, dimensions),
        )
        chunks = {row[0]: RetrievedChunk(*row) for row in cur.fetchall()}
    return [chunks[chunk_id] for chunk_id in order if chunk_id in chunks]
