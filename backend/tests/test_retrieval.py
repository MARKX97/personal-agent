from unittest.mock import MagicMock, patch

import psycopg
import pytest

from knowledge_assistant.ai.retrieval.citations import (
    build_citation_summary,
    format_evidence,
    select_answer_citations,
    validate_citations,
)
from knowledge_assistant.ai.retrieval.fusion import (
    build_keyword_query,
    reciprocal_rank_fusion,
)
from knowledge_assistant.ai.retrieval.search import (
    RetrievedChunk,
    _merge_code_block,
    search_chunks,
)
from knowledge_assistant.repo.keyword import KeywordHit, search_chunks_by_keyword


def _chunk(chunk_id: int = 10) -> RetrievedChunk:
    return RetrievedChunk(chunk_id, "React", "react.md", "Hooks", "useEffect", 0.1)


def test_format_evidence_assigns_local_citation_numbers() -> None:
    evidence = format_evidence([_chunk(), _chunk(11)])
    assert evidence.startswith("[1] 来源：React / Hooks")
    assert "[2] 来源：React / Hooks" in evidence


def test_build_citation_summary_prefers_readable_prose_before_code() -> None:
    summary = build_citation_summary(
        "项目经历",
        "从0搭建项目 / 框架 / 主应用使用简单的订阅发布模式",
        "```javascript\nclass EventBus {}\n```",
    )
    assert summary == ("项目经历 · 主应用使用简单的订阅发布模式：包含代码示例或结构化片段。")


def test_validate_citations_accepts_only_retrieved_evidence() -> None:
    assert validate_citations("结论 [1]，补充 [2]", 2) == [1, 2]


def test_select_answer_citations_filters_unused_and_remaps_numbers() -> None:
    chunks = [_chunk(10), _chunk(11), _chunk(12)]

    answer, selected = select_answer_citations("先看 [3]，再看 [1]。", chunks)

    assert answer == "先看 [1]，再看 [2]。"
    assert [chunk.chunk_id for chunk in selected] == [12, 10]


@pytest.mark.parametrize("answer", ["结论 [0]", "结论 [3]", "没有引用"])
def test_validate_citations_rejects_missing_or_fabricated_ids(answer: str) -> None:
    with pytest.raises(ValueError):
        validate_citations(answer, 2)


def _hybrid_conn() -> tuple[MagicMock, MagicMock]:
    """按 search_chunks 的调用顺序准备数据库返回：向量候选、分词结果、关键词候选、最终明细。"""
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    # 分词结果走 fetchone，其余查询走 fetchall
    cursor.fetchone.return_value = (["防", "抖", " ", "，", "函数"],)
    cursor.fetchall.side_effect = [
        [(1,), (2,)],  # 向量检索候选
        [(3, 9.5), (2, 4.0)],  # 关键词检索候选
        [
            (1, 101, 0, None, "React", "react.md", "Hooks", "useEffect", 0.1),
            (2, 102, 0, None, "JS", "JS.md", "异步", "防抖", 0.2),
            (3, 103, 0, None, "面试", "面试.md", "手写", "防抖函数", 0.3),
        ],
    ]
    return conn, cursor


def test_search_chunks_fuses_vector_and_keyword_results_with_rrf() -> None:
    conn, cursor = _hybrid_conn()
    with patch("knowledge_assistant.ai.retrieval.search.embed_texts", return_value=[[0.1, 0.2]]):
        # chunk 2 被两路同时检回，排第一；chunk 1、3 各被一路检回，并列时按 chunk_id 排序
        result = search_chunks(conn, "防抖函数怎么写", "key", "url", "model", 2, 3, 3)
    assert [chunk.chunk_id for chunk in result] == [2, 1, 3]
    # 关键词分支只用真正的词：空白和标点被去掉，每个词在两个字段里各查一次
    keyword_params = cursor.execute.call_args_list[2].args[1]
    assert keyword_params == (
        'content:"防" OR heading_path:"防" OR content:"抖" OR heading_path:"抖" '
        'OR content:"函数" OR heading_path:"函数"',
        3,
    )
    # 最终明细按融合后的顺序取回，并带上邻接查询所需的索引元数据
    assert cursor.execute.call_args_list[3].args[1] == ("[0.1,0.2]", [2, 1, 3], "model", 2)


def test_search_chunks_without_keyword_matches_falls_back_to_vector_order() -> None:
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (["，"],)  # 只有标点，拼不出关键词查询
    cursor.fetchall.side_effect = [
        [(1,), (2,)],
        [(1, 101, 0, None, "React", "react.md", "Hooks", "useEffect", 0.1)],
    ]
    with patch("knowledge_assistant.ai.retrieval.search.embed_texts", return_value=[[0.1, 0.2]]):
        result = search_chunks(conn, "，，", "key", "url", "model", 2, 2)
    assert result == [_chunk(1)]
    # 没有关键词查询时不会执行关键词检索
    executed = [call.args[0] for call in cursor.execute.call_args_list]
    # 依次是：向量候选、查询词分词、最终明细；中间没有关键词检索
    assert len(executed) == 3
    assert executed[0].startswith("SELECT c.chunk_id FROM chunks")
    assert executed[1].startswith("SELECT %s::pdb.")
    assert executed[2].startswith("SELECT c.chunk_id, c.doc_id, c.chunk_index")


def test_search_chunks_vector_only_skips_keyword_branch() -> None:
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchall.side_effect = [
        [(1,), (2,)],
        [
            (1, 101, 0, None, "React", "react.md", "Hooks", "useEffect", 0.1),
            (2, 102, 0, None, "JS", "JS.md", "异步", "防抖", 0.2),
        ],
    ]
    with patch("knowledge_assistant.ai.retrieval.search.embed_texts", return_value=[[0.1, 0.2]]):
        result = search_chunks(conn, "防抖", "key", "url", "model", 2, 2, hybrid=False)
    assert [chunk.chunk_id for chunk in result] == [1, 2]


@pytest.mark.parametrize(
    ("top_k", "candidate_pool"),
    [(0, 2), (-1, 2), (2, 0), (2, 1)],
)
def test_search_chunks_rejects_invalid_limits(top_k: int, candidate_pool: int) -> None:
    with pytest.raises(ValueError), patch("knowledge_assistant.ai.retrieval.search.embed_texts"):
        search_chunks(MagicMock(), "问题", "key", "url", "model", 2, top_k, candidate_pool)


def _broken_keyword_conn() -> tuple[MagicMock, MagicMock]:
    """关键词检索报错的数据库：向量候选、分词结果、关键词检索抛错、最终明细。"""
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (["防", "抖"],)
    cursor.fetchall.side_effect = [
        [(1,), (2,)],
        psycopg.errors.InternalError("`chunks` does not contain a `USING paradedb` index"),
        [
            (1, 101, 0, None, "React", "react.md", "Hooks", "useEffect", 0.1),
            (2, 102, 0, None, "JS", "JS.md", "异步", "防抖", 0.2),
        ],
    ]
    return conn, cursor


def test_search_chunks_falls_back_to_vector_only_when_keyword_index_is_missing() -> None:
    conn, cursor = _broken_keyword_conn()
    with (
        patch("knowledge_assistant.ai.retrieval.search.embed_texts", return_value=[[0.1, 0.2]]),
        patch("knowledge_assistant.ai.retrieval.search.has_keyword_index", return_value=False),
    ):
        result = search_chunks(conn, "防抖", "key", "url", "model", 2, 2)
    # 问答不中断：退回只用向量检索的结果
    assert [chunk.chunk_id for chunk in result] == [1, 2]


def test_search_chunks_reraises_keyword_errors_when_index_exists() -> None:
    conn, _ = _broken_keyword_conn()
    with (
        patch("knowledge_assistant.ai.retrieval.search.embed_texts", return_value=[[0.1, 0.2]]),
        patch("knowledge_assistant.ai.retrieval.search.has_keyword_index", return_value=True),
        pytest.raises(psycopg.errors.InternalError),
    ):
        search_chunks(conn, "防抖", "key", "url", "model", 2, 2)


def test_search_chunks_reuses_a_question_vector_instead_of_embedding_again() -> None:
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchall.side_effect = [
        [(1,)],
        [(1, 101, 0, None, "React", "react.md", "Hooks", "useEffect", 0.1)],
    ]
    with patch("knowledge_assistant.ai.retrieval.search.embed_texts") as embed:
        search_chunks(
            conn, "防抖", "key", "url", "model", 2, 2, hybrid=False, question_vector=[0.1, 0.2]
        )
    embed.assert_not_called()
    assert cursor.execute.call_args_list[0].args[1][2] == "[0.1,0.2]"


def test_merge_code_block_falls_back_to_plain_join_for_unexpected_format() -> None:
    fenced = "```javascript\nconst a = 1;\n```"

    assert _merge_code_block([fenced]) == fenced
    assert _merge_code_block([fenced, "plain text"]) == f"{fenced}\nplain text"
    assert _merge_code_block([fenced, "```\nunclosed"]) == f"{fenced}\n```\nunclosed"


def test_search_chunks_merges_code_hit_into_one_complete_result() -> None:
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchall.side_effect = [
        [(3,), (4,), (5,)],
        [
            (
                3,
                101,
                57,
                7,
                "JS",
                "yuque_docs/JS.md",
                "手写题 / Promise相关",
                "```javascript\npart 3\n```",
                0.1,
            ),
            (
                4,
                101,
                58,
                7,
                "JS",
                "yuque_docs/JS.md",
                "手写题 / Promise相关",
                "```javascript\npart 4\n```",
                0.2,
            ),
            (
                5,
                101,
                99,
                9,
                "JS",
                "yuque_docs/JS.md",
                "手写题 / Promise相关",
                "```javascript\nother block\n```",
                0.3,
            ),
        ],
        [
            (
                3,
                1,
                101,
                55,
                7,
                "JS",
                "yuque_docs/JS.md",
                "手写题 / Promise相关",
                "```javascript\npart 1\n```",
                0.3,
            ),
            (
                3,
                2,
                101,
                56,
                7,
                "JS",
                "yuque_docs/JS.md",
                "手写题 / Promise相关",
                "```javascript\npart 2\n```",
                0.2,
            ),
            (
                3,
                3,
                101,
                57,
                7,
                "JS",
                "yuque_docs/JS.md",
                "手写题 / Promise相关",
                "```javascript\npart 3\n```",
                0.1,
            ),
            (
                3,
                4,
                101,
                58,
                7,
                "JS",
                "yuque_docs/JS.md",
                "手写题 / Promise相关",
                "```javascript\npart 4\n```",
                0.4,
            ),
            (
                3,
                6,
                101,
                59,
                7,
                "JS",
                "yuque_docs/JS.md",
                "手写题 / Promise相关",
                "```javascript\npart 5\n```",
                0.5,
            ),
            (
                3,
                7,
                101,
                60,
                7,
                "JS",
                "yuque_docs/JS.md",
                "手写题 / Promise相关",
                "```javascript\npart 6\n```",
                0.6,
            ),
            (
                5,
                5,
                101,
                99,
                9,
                "JS",
                "yuque_docs/JS.md",
                "手写题 / Promise相关",
                "```javascript\nother block\n```",
                0.3,
            ),
        ],
    ]

    with patch("knowledge_assistant.ai.retrieval.search.embed_texts", return_value=[[0.1, 0.2]]):
        result = search_chunks(conn, "MyPromise", "key", "url", "model", 2, 3, 3, hybrid=False)

    assert [chunk.chunk_id for chunk in result] == [1, 5]
    assert [chunk.content for chunk in result] == [
        "```javascript\n" + "\n".join(f"part {index}" for index in range(1, 7)) + "\n```",
        "```javascript\nother block\n```",
    ]
    assert result[0].distance == 0.1
    group_sql, group_params = cursor.execute.call_args_list[2].args
    assert "n.code_block_index = a.code_block_index" in group_sql
    assert "n.chunk_index BETWEEN" not in group_sql
    assert "n.heading_path = a.heading_path" not in group_sql
    assert group_params == ("[0.1,0.2]", [3, 5], "model", 2)


def test_build_keyword_query_drops_noise_and_quotes_every_term() -> None:
    query = build_keyword_query(["or", "and", "或", " ", "！", "or", 'a"b', "tree"])
    assert query == (
        'content:"or" OR heading_path:"or" OR content:"and" OR heading_path:"and" '
        'OR content:"或" OR heading_path:"或" OR content:"ab" OR heading_path:"ab" '
        'OR content:"tree" OR heading_path:"tree"'
    )
    assert build_keyword_query(["。", " "]) == ""


def test_reciprocal_rank_fusion_rewards_agreement_between_rankings() -> None:
    # 9 和 1 都被两路检回，名次靠前的 9 总分更高；
    # 只被一路检回的 3（第 2 名）排在 2（第 3 名）前面
    assert reciprocal_rank_fusion([[1, 9, 2], [9, 3, 1]]) == [9, 1, 3, 2]
    # 只有一路时保持原顺序；输入为空时返回空
    assert reciprocal_rank_fusion([[5, 4]]) == [5, 4]
    assert reciprocal_rank_fusion([[], []]) == []


def test_reciprocal_rank_fusion_rejects_invalid_k() -> None:
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([[1]], k=0)


def test_keyword_search_builds_bm25_query_and_returns_scores() -> None:
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [(7, 2.5), (8, 1.25)]
    assert search_chunks_by_keyword(conn, 'content:"a"', 5) == [
        KeywordHit(7, 2.5),
        KeywordHit(8, 1.25),
    ]
    assert cursor.execute.call_args.args == (
        "SELECT c.chunk_id, paradedb.score(c.ctid) FROM chunks c "
        "WHERE content @@@ %s ORDER BY 2 DESC LIMIT %s",
        ('content:"a"', 5),
    )
