import json
import os
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch
from urllib.request import Request

import psycopg
import pytest

from knowledge_assistant.ai.pipeline.chunker import chunk_markdown
from knowledge_assistant.ai.pipeline.embedder import embed_texts
from knowledge_assistant.ai.pipeline.image_ocr import ImageOcrResult, ocr_markdown_images
from knowledge_assistant.ai.pipeline.ingest import ingest
from knowledge_assistant.ai.pipeline.quality import load_documents
from knowledge_assistant.config import Settings


def test_chunk_markdown_tracks_nested_heading_path() -> None:
    chunks = chunk_markdown("intro\n\n## Parent\ntext\n\n### Child\nmore")
    assert chunks == [("", "intro"), ("Parent", "text"), ("Parent / Child", "more")]


def test_chunk_markdown_splits_long_sections_by_paragraph() -> None:
    chunks = chunk_markdown("## Heading\n" + "a" * 700 + "\n\n" + "b" * 700)
    assert len(chunks) == 2
    assert all(path == "Heading" for path, _ in chunks)


def test_chunk_markdown_enforces_limit_on_single_long_paragraph() -> None:
    text = "x" * 2401
    chunks = chunk_markdown(f"## Heading\n{text}")

    assert [len(content) for _, content in chunks] == [1200, 1200, 1]
    assert "".join(content for _, content in chunks) == text


def test_chunk_markdown_ignores_headings_inside_fenced_code() -> None:
    chunks = chunk_markdown("## Notes\n```md\n# code sample\n```\nend")
    assert chunks == [("Notes", "```md\n# code sample\n```\nend")]


def test_embed_texts_batches_at_provider_limit_and_keeps_order() -> None:
    payloads = []
    timeouts = []

    class Response:
        def __init__(self, items: list[str]) -> None:
            self.items = items

        def __enter__(self) -> "Response":
            return self

        def __exit__(
            self, exc_type: object | None, exc: object | None, traceback: object | None
        ) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps(
                {
                    "data": [
                        {"index": index, "embedding": [float(item)]}
                        for index, item in enumerate(self.items)
                    ]
                }
            ).encode()

    def fake_urlopen(request: Request, timeout: float) -> Response:
        payload = json.loads(cast(bytes, request.data))
        payloads.append(payload)
        timeouts.append(timeout)
        return Response(payload["input"])

    with patch("knowledge_assistant.ai.pipeline.embedder.urlopen", fake_urlopen):
        result = embed_texts([str(i) for i in range(11)], "key", "https://api.test/v1", "m", 1)

    assert [len(payload["input"]) for payload in payloads] == [10, 1]
    assert result == [[float(i)] for i in range(11)]
    # 不传 timeout 时用代码里的默认值 60 秒
    assert timeouts == [60, 60]


def test_embed_texts_uses_the_timeout_it_is_given() -> None:
    timeouts = []

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(
            self, exc_type: object | None, exc: object | None, traceback: object | None
        ) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps({"data": [{"index": 0, "embedding": [0.5]}]}).encode()

    def fake_urlopen(request: Request, timeout: float) -> Response:
        timeouts.append(timeout)
        return Response()

    with patch("knowledge_assistant.ai.pipeline.embedder.urlopen", fake_urlopen):
        embed_texts(["文本"], "key", "https://api.test/v1", "m", 1, timeout=5)

    assert timeouts == [5]


def test_load_documents_rejects_short_and_accepts_duplicate_content(tmp_path: Path) -> None:
    (tmp_path / "short.md").write_text("short", encoding="utf-8")
    (tmp_path / "one.md").write_text("x" * 200, encoding="utf-8")
    (tmp_path / "two.md").write_text("x" * 200, encoding="utf-8")
    documents, rejected = load_documents(tmp_path, "yuque")
    assert [doc.title for doc in documents] == ["one", "two"]
    assert rejected[0].source_path.endswith("short.md")
    assert rejected[0].reason == "少于 200 个字符"


def test_load_documents_rejects_invalid_utf8(tmp_path: Path) -> None:
    (tmp_path / "bad.md").write_bytes(b"\xff" * 240)
    documents, rejected = load_documents(tmp_path, "github")
    assert documents == []
    assert rejected[0].source_path.endswith("bad.md")
    assert rejected[0].reason == "不是 UTF-8 编码"


def test_ocr_markdown_images_appends_quoted_text_and_keeps_image_link() -> None:
    markdown = "![登录报错](https://cdn.nlark.com/error.png)"
    calls: list[tuple[str, str]] = []

    def recognize(image_url: str, languages: str) -> str:
        calls.append((image_url, languages))
        return "错误码 401\n请重新登录"

    result = ocr_markdown_images(markdown, "chi_sim+eng", recognize)

    assert "![登录报错](https://cdn.nlark.com/error.png)" in result.content
    assert "图片 OCR（登录报错；来源：https://cdn.nlark.com/error.png）" in result.content
    assert "> 错误码 401\n> 请重新登录" in result.content
    assert result.result_hash is not None
    assert result.failures == ()
    assert calls == [("https://cdn.nlark.com/error.png", "chi_sim+eng")]


def test_ocr_markdown_images_caches_repeated_image_and_reports_failures() -> None:
    url = "https://cdn.nlark.com/unavailable.png"
    markdown = f"![图 1]({url})\n\n![图 2]({url})"
    calls = 0

    def fail(_image_url: str, _languages: str) -> str:
        nonlocal calls
        calls += 1
        raise RuntimeError("OCR 引擎不可用")

    result = ocr_markdown_images(markdown, "chi_sim+eng", fail)

    assert result.content == markdown
    assert result.result_hash is None
    assert result.failures == (f"{url}: OCR 引擎不可用", f"{url}: OCR 引擎不可用")
    assert calls == 1


def test_ingest_is_idempotent_and_increments_only_changed_document(tmp_path: Path) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("设置 TEST_DATABASE_URL 后运行数据库集成测试")

    yuque_dir = tmp_path / "yuque"
    github_dir = tmp_path / "github"
    yuque_dir.mkdir()
    github_dir.mkdir()
    first = yuque_dir / "first.md"
    second = github_dir / "second.md"
    shortened = yuque_dir / "shortened.md"
    first.write_text("## First\n" + "alpha " * 50, encoding="utf-8")
    second.write_text("## Second\n" + "beta " * 50, encoding="utf-8")
    shortened.write_text("## Shortened\n" + "gamma " * 50, encoding="utf-8")
    settings = Settings(
        database_url=database_url,
        embedding_api_key="test",
        embedding_dimensions=1024,
        _env_file=None,
    )
    vector = [0.0] * settings.embedding_dimensions
    source_paths = (str(first), str(second), str(shortened))

    def fake_embed(texts: list[str], *_args: object) -> list[list[float]]:
        return [vector[:] for _ in texts]

    try:
        with patch("knowledge_assistant.ai.pipeline.ingest.embed_texts", fake_embed):
            initial = ingest(settings, yuque_dir, github_dir)
            with psycopg.connect(database_url) as conn:
                initial_counts = _document_and_chunk_counts(conn, source_paths)
            repeated = ingest(settings, yuque_dir, github_dir)
            with psycopg.connect(database_url) as conn:
                repeated_counts = _document_and_chunk_counts(conn, source_paths)
                conn.execute(
                    "UPDATE chunks SET content=repeat('x', 1201) WHERE doc_id = "
                    "(SELECT doc_id FROM documents WHERE source_path=%s) "
                    "AND chunk_index=0",
                    (str(first),),
                )
            repaired = ingest(settings, yuque_dir, github_dir)
            with psycopg.connect(database_url) as conn:
                oversized_count = conn.execute(
                    "SELECT count(*) FROM chunks c JOIN documents d USING (doc_id) "
                    "WHERE d.source_path = ANY(%s) AND char_length(c.content) > 1200",
                    (list(source_paths),),
                ).fetchone()
                assert oversized_count is not None
            changed_model_settings = settings.model_copy(
                update={"embedding_model": "text-embedding-v3"}
            )
            model_changed = ingest(changed_model_settings, yuque_dir, github_dir)
            with psycopg.connect(database_url) as conn:
                model_changed_counts = _document_and_chunk_counts(conn, source_paths)
            first.write_text("## First changed\n" + "delta " * 50, encoding="utf-8")
            shortened.write_text("too short", encoding="utf-8")
            changed = ingest(changed_model_settings, yuque_dir, github_dir)

        assert (initial.inserted, initial.skipped) == (3, 0)
        assert (repeated.inserted, repeated.updated, repeated.skipped) == (0, 0, 3)
        assert (repaired.updated, repaired.skipped, oversized_count[0]) == (1, 2, 0)
        assert (model_changed.updated, model_changed.skipped) == (3, 0)
        assert (changed.inserted, changed.updated, changed.skipped) == (0, 1, 1)
        assert any(item.endswith("shortened.md: 少于 200 个字符") for item in changed.rejected)
        assert initial_counts == repeated_counts == model_changed_counts == (3, 3)
        with psycopg.connect(database_url) as conn:
            version_rows = conn.execute(
                "SELECT source_path, version FROM documents WHERE source_path = ANY(%s)",
                (list(source_paths),),
            ).fetchall()
            versions: dict[str, int] = dict(version_rows)
            count_row = conn.execute(
                "SELECT count(*) FROM chunks c JOIN documents d USING (doc_id) "
                "WHERE d.source_path = ANY(%s)",
                (list(source_paths),),
            ).fetchone()
            assert count_row is not None
            chunk_count = count_row[0]
        assert versions == {source_paths[0]: 2, source_paths[1]: 1}
        assert chunk_count == 2
    finally:
        with psycopg.connect(database_url) as conn:
            for source_path in source_paths:
                conn.execute("DELETE FROM documents WHERE source_path = %s", (source_path,))


def test_ingest_commits_each_document_before_processing_the_next(tmp_path: Path) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("设置 TEST_DATABASE_URL 后运行数据库集成测试")

    source_dir = tmp_path / "source"
    source_dir.mkdir()
    first = source_dir / "a.md"
    second = source_dir / "b.md"
    first.write_text("## First\n" + "alpha " * 50, encoding="utf-8")
    second.write_text("## Second\n" + "beta " * 50, encoding="utf-8")
    settings = Settings(database_url=database_url, embedding_dimensions=1024, _env_file=None)
    source_paths = (str(first), str(second))
    calls = 0

    def fail_on_second_document(texts: list[str], *_args: object) -> list[list[float]]:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("injected embedding failure")
        return [[0.0] * settings.embedding_dimensions for _ in texts]

    try:
        with (
            patch("knowledge_assistant.ai.pipeline.ingest.embed_texts", fail_on_second_document),
            pytest.raises(RuntimeError, match="injected embedding failure"),
        ):
            ingest(settings, source_dir, source_dir / "missing")
        with psycopg.connect(database_url) as conn:
            rows = conn.execute(
                "SELECT source_path FROM documents WHERE source_path = ANY(%s)",
                (list(source_paths),),
            ).fetchall()
        assert rows == [(source_paths[0],)]
    finally:
        with psycopg.connect(database_url) as conn:
            for source_path in source_paths:
                conn.execute("DELETE FROM documents WHERE source_path = %s", (source_path,))


def test_ingest_indexes_ocr_text_once_and_skips_unchanged_image(tmp_path: Path) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("设置 TEST_DATABASE_URL 后运行数据库集成测试")

    yuque_dir = tmp_path / "yuque"
    github_dir = tmp_path / "github"
    yuque_dir.mkdir()
    github_dir.mkdir()
    source = yuque_dir / "image.md"
    source.write_text(
        "## Screenshot\n![登录报错](https://cdn.nlark.com/error.png)\n" + "背景说明 " * 50,
        encoding="utf-8",
    )
    settings = Settings(database_url=database_url, embedding_dimensions=1024, _env_file=None)
    source_path = str(source)
    calls = 0

    def fake_ocr(content: str, _languages: str) -> ImageOcrResult:
        nonlocal calls
        calls += 1
        return ImageOcrResult(f"{content}\n\n图片 OCR（登录报错）：\n> 错误码 401", "ocr-hash", ())

    def fake_embed(texts: list[str], *_args: object) -> list[list[float]]:
        return [[0.0] * settings.embedding_dimensions for _ in texts]

    try:
        with (
            patch("knowledge_assistant.ai.pipeline.ingest.ocr_markdown_images", fake_ocr),
            patch("knowledge_assistant.ai.pipeline.ingest.embed_texts", fake_embed),
        ):
            initial = ingest(settings, yuque_dir, github_dir)
            repeated = ingest(settings, yuque_dir, github_dir)
        with psycopg.connect(database_url) as conn:
            row = conn.execute(
                "SELECT d.image_ocr_hash, c.content FROM documents d "
                "JOIN chunks c USING (doc_id) WHERE d.source_path=%s",
                (source_path,),
            ).fetchone()
        assert row is not None
        assert row[0] == "ocr-hash"
        assert "错误码 401" in row[1]
        assert (initial.inserted, repeated.skipped, calls) == (1, 1, 1)
    finally:
        with psycopg.connect(database_url) as conn:
            conn.execute("DELETE FROM documents WHERE source_path=%s", (source_path,))


def _document_and_chunk_counts(
    conn: psycopg.Connection[Any], source_paths: tuple[str, ...]
) -> tuple[int, int]:
    document_count = conn.execute(
        "SELECT count(*) FROM documents WHERE source_path = ANY(%s)", (list(source_paths),)
    ).fetchone()
    chunk_count = conn.execute(
        "SELECT count(*) FROM chunks c JOIN documents d USING (doc_id) "
        "WHERE d.source_path = ANY(%s)",
        (list(source_paths),),
    ).fetchone()
    assert document_count is not None and chunk_count is not None
    return document_count[0], chunk_count[0]
