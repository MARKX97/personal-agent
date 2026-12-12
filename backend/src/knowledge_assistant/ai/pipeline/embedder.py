"""通义千问 OpenAI 兼容 embedding 客户端。"""

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

MAX_BATCH_SIZE = 10


def embed_texts(
    texts: list[str], api_key: str, base_url: str, model: str, dimensions: int
) -> list[list[float]]:
    """调用 embeddings 接口；异常包含服务端返回的错误信息。"""
    if not api_key:
        raise ValueError("缺少 EMBEDDING_API_KEY，请在 backend/.env 配置")
    vectors: list[list[float]] = []
    for start in range(0, len(texts), MAX_BATCH_SIZE):
        batch = texts[start : start + MAX_BATCH_SIZE]
        request = Request(
            f"{base_url.rstrip('/')}/embeddings",
            data=json.dumps({"model": model, "input": batch, "dimensions": dimensions}).encode(),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=60) as response:
                payload = json.loads(response.read())
        except (HTTPError, URLError) as exc:
            raise RuntimeError(f"Embedding 请求失败: {exc}") from exc
        data = sorted(payload["data"], key=lambda item: item["index"])
        batch_vectors = [item["embedding"] for item in data]
        if len(batch_vectors) != len(batch) or any(
            len(vector) != dimensions for vector in batch_vectors
        ):
            raise ValueError("Embedding 返回数量或向量维度不匹配")
        vectors.extend(batch_vectors)
    if len(vectors) != len(texts):
        raise ValueError("Embedding 返回数量或向量维度不匹配")
    return vectors
