"""混合检索的纯函数：拼接关键词查询、RRF 融合。不访问数据库。"""

import re
from collections.abc import Iterable, Sequence

KEYWORD_FIELDS = ("content", "heading_path")
_PUNCTUATION = re.compile(r"^[\W_]+$")


def build_keyword_query(tokens: Iterable[str]) -> str:
    """把分词结果拼成 BM25 查询语句。

    去掉空白、标点和重复的词；每个词在正文字段和标题路径字段里各查一次，词与词之间是 OR，
    所以命中的词越多、词越少见，得分越高，不会因为某个词没出现就查不到。
    """
    terms = list(dict.fromkeys(token.replace('"', "").replace("\\", "") for token in tokens))
    terms = [term for term in terms if term.strip() and not _PUNCTUATION.match(term)]
    return " OR ".join(f'{field}:"{term}"' for term in terms for field in KEYWORD_FIELDS)


def reciprocal_rank_fusion(rankings: Sequence[Sequence[int]], k: int = 60) -> list[int]:
    """合并多份排序：每条结果按"1 / (k + 名次)"累加得分，总分高的排在前面。

    只看名次不看原始分数，所以向量距离和 BM25 得分不需要换算就能合并。
    得分相同时按 chunk_id 升序，保证同样的输入得到同样的输出。
    """
    if k < 1:
        raise ValueError("k 必须大于 0")
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, 1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=lambda chunk_id: (-scores[chunk_id], chunk_id))
