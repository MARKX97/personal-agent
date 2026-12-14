"""基于检索证据生成回答。"""

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from knowledge_assistant.ai.retrieval.citations import format_evidence, validate_citations
from knowledge_assistant.ai.retrieval.search import RetrievedChunk, search_chunks
from knowledge_assistant.config import Settings
from knowledge_assistant.repo.db import get_connection


def complete_answer(question: str, evidence: str, settings: Settings) -> str:
    """调用 OpenAI 兼容 Chat Completions API。"""
    if not settings.chat_api_key:
        raise ValueError("缺少 CHAT_API_KEY，请在 backend/.env 配置")
    request = Request(
        f"{settings.chat_base_url.rstrip('/')}/chat/completions",
        data=json.dumps(
            {
                "model": settings.chat_model,
                "messages": [
                    {
                        "role": "system",
                        "content": "你是个人知识库助手。只根据给定证据回答；证据不足时明确说明。"
                        "每个事实性结论都必须引用证据编号，格式如 [1]。不得编造编号。",
                    },
                    {"role": "user", "content": f"问题：{question}\n\n证据：\n{evidence}"},
                ],
                "temperature": 0,
            }
        ).encode(),
        headers={
            "Authorization": f"Bearer {settings.chat_api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=settings.request_timeout_seconds) as response:
            payload = json.loads(response.read())
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"Chat 请求失败: {exc}") from exc
    return str(payload["choices"][0]["message"]["content"])


def answer_question(settings: Settings, question: str) -> tuple[str, list[RetrievedChunk]]:
    """检索证据并生成经引用编号校验的回答。"""
    with get_connection(settings.database_url) as conn:
        chunks = search_chunks(
            conn,
            question,
            settings.embedding_api_key,
            settings.embedding_base_url,
            settings.embedding_model,
            settings.embedding_dimensions,
            settings.retrieval_top_k,
            settings.retrieval_candidate_pool,
            settings.rrf_k,
            timeout=settings.request_timeout_seconds,
        )
    if not chunks:
        return "知识库中没有找到相关证据。", []
    answer = complete_answer(question, format_evidence(chunks), settings)
    validate_citations(answer, len(chunks))
    return answer, chunks
