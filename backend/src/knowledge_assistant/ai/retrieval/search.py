"""混合检索服务：向量检索与 BM25 关键词检索的结果用 RRF 合并。"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import psycopg

from knowledge_assistant.ai.pipeline.embedder import embed_texts
from knowledge_assistant.ai.retrieval.fusion import build_keyword_query, reciprocal_rank_fusion
from knowledge_assistant.repo.keyword import search_chunks_by_keyword, tokenize_keyword_query
from knowledge_assistant.repo.schema import KEYWORD_INDEX, has_keyword_index

logger = logging.getLogger(__name__)
CODE_FENCE_MARKER = "```"


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int
    title: str
    source_path: str
    heading_path: str
    content: str
    distance: float


@dataclass(frozen=True)
class _ChunkRecord:
    doc_id: int
    chunk_index: int
    code_block_index: int | None
    chunk: RetrievedChunk


def _chunk_record(row: Sequence[Any]) -> _ChunkRecord:
    return _ChunkRecord(
        doc_id=row[1],
        chunk_index=row[2],
        code_block_index=row[3],
        chunk=RetrievedChunk(
            chunk_id=row[0],
            title=row[4],
            source_path=row[5],
            heading_path=row[6],
            content=row[7],
            distance=row[8],
        ),
    )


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


def _merge_code_block(contents: Sequence[str]) -> str:
    """把同一代码块的各子 chunk 拼回一个完整的 fenced code block。

    子 chunk 由切块器按同一规则生成：首行是围栏加语言标记，末行是围栏，中间是代码原文。
    合并时去掉每一段自带的围栏，只保留第一段的开头和最后一段的结尾。
    任一段不符合这个格式时，退回为原样用换行拼接，不丢内容。
    """
    bodies: list[str] = []
    for content in contents:
        lines = content.split("\n")
        if (
            len(lines) < 2
            or not lines[0].startswith(CODE_FENCE_MARKER)
            or not lines[-1].startswith(CODE_FENCE_MARKER)
            or set(lines[-1]) != {"`"}
        ):
            return "\n".join(contents)
        bodies.append("\n".join(lines[1:-1]))
    return "\n".join([contents[0].split("\n", 1)[0], *bodies, contents[-1].rsplit("\n", 1)[-1]])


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
    """检索相关 chunk，并在命中代码时取回完整 fenced code block。

    混合检索（hybrid=True）时，向量检索和关键词检索各取前 candidate_pool 条，
    用 RRF 合并后取前 top_k 条；hybrid=False 时只取向量检索的前 top_k 条。
    命中 fenced code 时，额外取回同一代码块的全部子 chunk，并合并成一条结果（去掉各子 chunk
    自带的围栏，拼回一个完整的 fenced code block；chunk_id 取其中最小的子 chunk，
    distance 取最小值）；因此结果条数可能多于 top_k。代码块分组元数据由 make ingest 写入。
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
            "SELECT c.chunk_id, c.doc_id, c.chunk_index, c.code_block_index, d.title, "
            "d.source_path, c.heading_path, c.content, "
            "c.embedding <=> %s::vector AS distance "
            "FROM chunks c JOIN documents d ON d.doc_id = c.doc_id "
            "WHERE c.chunk_id = ANY(%s) AND d.embedding_model = %s "
            "AND d.embedding_dimensions = %s",
            (vector_literal, order, model, dimensions),
        )
        records = {row[0]: _chunk_record(row) for row in cur.fetchall()}
        code_group_anchors: dict[tuple[int, int], int] = {}
        ungrouped_code_ids: list[int] = []
        for chunk_id in order:
            record = records.get(chunk_id)
            if record is None or CODE_FENCE_MARKER not in record.chunk.content:
                continue
            if record.code_block_index is None:
                ungrouped_code_ids.append(chunk_id)
            else:
                code_group_anchors.setdefault((record.doc_id, record.code_block_index), chunk_id)
        if ungrouped_code_ids:
            logger.warning(
                "检索到尚无代码块分组元数据的 chunk %s；运行 make ingest 回填后才能取回完整代码块",
                ungrouped_code_ids,
            )
        expanded_by_anchor: dict[int, list[_ChunkRecord]] = {}
        if code_group_anchors:
            cur.execute(
                "SELECT a.chunk_id, n.chunk_id, n.doc_id, n.chunk_index, n.code_block_index, "
                "d.title, d.source_path, n.heading_path, n.content, "
                "n.embedding <=> %s::vector AS distance "
                "FROM chunks a "
                "JOIN chunks n ON n.doc_id = a.doc_id "
                "AND n.code_block_index = a.code_block_index "
                "JOIN documents d ON d.doc_id = n.doc_id "
                "WHERE a.chunk_id = ANY(%s) AND a.code_block_index IS NOT NULL "
                "AND d.embedding_model = %s AND d.embedding_dimensions = %s "
                "ORDER BY a.chunk_id, n.chunk_index",
                (
                    vector_literal,
                    list(code_group_anchors.values()),
                    model,
                    dimensions,
                ),
            )
            for row in cur.fetchall():
                expanded_by_anchor.setdefault(row[0], []).append(_chunk_record(row[1:]))

    chunks: list[RetrievedChunk] = []
    seen_chunk_ids: set[int] = set()
    expanded_groups: set[tuple[int, int]] = set()
    for chunk_id in order:
        record = records.get(chunk_id)
        if record is None:
            continue
        group_key = (
            (record.doc_id, record.code_block_index)
            if record.code_block_index is not None and CODE_FENCE_MARKER in record.chunk.content
            else None
        )
        if group_key is not None and group_key in expanded_groups:
            continue
        if group_key is not None:
            expanded_groups.add(group_key)
        candidates = expanded_by_anchor.get(chunk_id) if group_key is not None else None
        result = record.chunk
        if candidates:
            members = sorted(candidates, key=lambda item: item.chunk_index)
            first = members[0].chunk
            # 同一代码块的子 chunk 合并为一条结果：完整代码、稳定的 chunk_id、最近的距离
            result = RetrievedChunk(
                chunk_id=min(member.chunk.chunk_id for member in members),
                title=first.title,
                source_path=first.source_path,
                heading_path=first.heading_path,
                content=_merge_code_block([member.chunk.content for member in members]),
                distance=min(member.chunk.distance for member in members),
            )
        if result.chunk_id not in seen_chunk_ids:
            chunks.append(result)
            seen_chunk_ids.add(result.chunk_id)
    return chunks
