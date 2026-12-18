"""可信源扫描、向量化与幂等入库。"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg

from knowledge_assistant.ai.pipeline.chunker import CHUNKER_VERSION, MAX_CHUNK_CHARS, chunk_markdown
from knowledge_assistant.ai.pipeline.embedder import embed_texts
from knowledge_assistant.ai.pipeline.image_ocr import has_markdown_images, ocr_markdown_images
from knowledge_assistant.ai.pipeline.quality import (
    RejectedDocument,
    SourceDocument,
    load_documents,
)
from knowledge_assistant.config import Settings
from knowledge_assistant.repo.schema import ensure_extensions, ensure_tables


@dataclass(frozen=True)
class IngestReport:
    inserted: int
    updated: int
    skipped: int
    rejected: tuple[str, ...]
    image_ocr_failures: tuple[str, ...]


def _stored_chunk_metadata(
    conn: psycopg.Connection[Any], doc_id: int
) -> list[tuple[int, str, str, int | None]]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT chunk_index, heading_path, content, code_block_index "
            "FROM chunks WHERE doc_id=%s ORDER BY chunk_index",
            (doc_id,),
        )
        return cur.fetchall()


def ingest(
    settings: Settings, yuque_dir: Path | None = None, github_dir: Path | None = None
) -> IngestReport:
    """扫描两类语料并按内容 hash 增量更新数据库。"""
    docs: list[SourceDocument] = []
    rejected: list[RejectedDocument] = []
    root = Path(__file__).resolve().parents[5]
    sources = (
        (yuque_dir or root / "yuque_docs", "yuque"),
        (github_dir or root / "project_docs", "github"),
    )
    for directory, source_type in sources:
        loaded, blocked = load_documents(directory, source_type)
        docs.extend(loaded)
        rejected.extend(blocked)

    inserted = updated = skipped = 0
    image_ocr_failures: list[str] = []
    with psycopg.connect(settings.database_url, autocommit=True) as conn:
        ensure_extensions(conn)
        ensure_tables(conn, settings.embedding_model, settings.embedding_dimensions)
        for rejected_doc in rejected:
            with conn.transaction(), conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM documents WHERE source_path = %s",
                    (rejected_doc.source_path,),
                )
        for doc in docs:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT d.doc_id, d.content_hash, d.version, d.embedding_model, "
                    "d.embedding_dimensions, d.image_ocr_hash, EXISTS (SELECT 1 FROM chunks c "
                    "WHERE c.doc_id=d.doc_id AND char_length(c.content) > %s), d.source_path, "
                    "d.chunker_version "
                    "FROM documents d "
                    "WHERE d.source_path = %s OR d.source_path LIKE %s "
                    "ORDER BY (d.source_path = %s) DESC LIMIT 1",
                    (
                        MAX_CHUNK_CHARS,
                        doc.source_path,
                        f"%/{doc.source_path}",
                        doc.source_path,
                    ),
                )
                prior = cur.fetchone()
            content_changed = prior is not None and prior[1] != doc.content_hash
            embedding_changed = prior is not None and (
                prior[3] != settings.embedding_model or prior[4] != settings.embedding_dimensions
            )
            oversized_chunks = prior is not None and prior[6]
            source_path_changed = prior is not None and prior[7] != doc.source_path
            chunker_changed = prior is not None and prior[8] != CHUNKER_VERSION
            contains_images = has_markdown_images(doc.content)
            should_run_ocr = contains_images and (
                prior is None
                or content_changed
                or embedding_changed
                or oversized_chunks
                or chunker_changed
                or prior[5] is None
                or source_path_changed
            )
            image_ocr = (
                ocr_markdown_images(doc.content, settings.ocr_languages) if should_run_ocr else None
            )
            if image_ocr:
                image_ocr_failures.extend(
                    f"{doc.source_path}: {failure}" for failure in image_ocr.failures
                )
            image_ocr_changed = (
                prior is not None
                and image_ocr is not None
                and image_ocr.result_hash is not None
                and image_ocr.result_hash != prior[5]
            )
            if (
                prior
                and image_ocr
                and image_ocr.failures
                and not content_changed
                and (
                    embedding_changed or oversized_chunks or chunker_changed or source_path_changed
                )
            ):
                skipped += 1
                continue
            if (
                prior
                and not content_changed
                and not embedding_changed
                and not oversized_chunks
                and not chunker_changed
                and not image_ocr_changed
                and (not source_path_changed or not contains_images)
            ):
                parts = chunk_markdown(doc.content)
                stored_chunks = _stored_chunk_metadata(conn, prior[0])
                metadata_updates: list[tuple[str, int | None, int]] = []
                stored_index = 0
                for heading, content, code_block_index in parts:
                    match_index = next(
                        (
                            index
                            for index in range(stored_index, len(stored_chunks))
                            if stored_chunks[index][2] == content
                        ),
                        None,
                    )
                    if match_index is None:
                        continue
                    chunk_index, stored_heading, _, stored_code_block_index = stored_chunks[
                        match_index
                    ]
                    if stored_heading != heading or stored_code_block_index != code_block_index:
                        metadata_updates.append((heading, code_block_index, chunk_index))
                    stored_index = match_index + 1
                if metadata_updates or source_path_changed:
                    with conn.transaction(), conn.cursor() as cur:
                        if metadata_updates:
                            cur.executemany(
                                "UPDATE chunks SET heading_path=%s, code_block_index=%s "
                                "WHERE doc_id=%s AND chunk_index=%s",
                                [
                                    (heading, code_block_index, prior[0], chunk_index)
                                    for heading, code_block_index, chunk_index in metadata_updates
                                ],
                            )
                        if source_path_changed:
                            cur.execute(
                                "UPDATE documents SET source_path=%s, synced_at=now() "
                                "WHERE doc_id=%s",
                                (doc.source_path, prior[0]),
                            )
                    updated += 1
                else:
                    skipped += 1
                continue
            indexed_content = image_ocr.content if image_ocr else doc.content
            parts = chunk_markdown(indexed_content)
            if not parts:
                rejected_doc = RejectedDocument(doc.source_path, "没有可入库正文")
                rejected.append(rejected_doc)
                if prior:
                    with conn.transaction(), conn.cursor() as cur:
                        cur.execute(
                            "DELETE FROM documents WHERE source_path = %s",
                            (doc.source_path,),
                        )
                continue
            image_ocr_hash = (
                image_ocr.result_hash
                if image_ocr
                else (prior[5] if prior and contains_images else None)
            )
            if (
                prior
                and chunker_changed
                and not content_changed
                and not embedding_changed
                and not oversized_chunks
                and not image_ocr_changed
                and not source_path_changed
            ):
                stored_parts = _stored_chunk_metadata(conn, prior[0])
                if len(parts) == len(stored_parts) and all(
                    stored_parts[index][0] == index and stored_parts[index][2] == text
                    for index, (_, text, _) in enumerate(parts)
                ):
                    group_metadata_updates = [
                        (heading, code_block_index, prior[0], index)
                        for index, (heading, _, code_block_index) in enumerate(parts)
                        if (
                            stored_parts[index][1] != heading
                            or stored_parts[index][3] != code_block_index
                        )
                    ]
                    with conn.transaction(), conn.cursor() as cur:
                        if group_metadata_updates:
                            cur.executemany(
                                "UPDATE chunks SET heading_path=%s, code_block_index=%s "
                                "WHERE doc_id=%s AND chunk_index=%s",
                                group_metadata_updates,
                            )
                        cur.execute(
                            "UPDATE documents SET image_ocr_hash=%s, chunker_version=%s, "
                            "synced_at=now() WHERE doc_id=%s",
                            (image_ocr_hash, CHUNKER_VERSION, prior[0]),
                        )
                    updated += 1
                    continue
            vectors = embed_texts(
                [part[1] for part in parts],
                settings.embedding_api_key,
                settings.embedding_base_url,
                settings.embedding_model,
                settings.embedding_dimensions,
                timeout=settings.request_timeout_seconds,
            )
            with conn.transaction(), conn.cursor() as cur:
                if prior:
                    doc_id, version = prior[0], prior[2]
                    cur.execute(
                        "UPDATE documents SET title=%s, source_type=%s, "
                        "source_path=%s, content_hash=%s, version=%s, "
                        "embedding_model=%s, embedding_dimensions=%s, "
                        "image_ocr_hash=%s, chunker_version=%s, synced_at=now() WHERE doc_id=%s",
                        (
                            doc.title,
                            doc.source_type,
                            doc.source_path,
                            doc.content_hash,
                            version + int(content_changed),
                            settings.embedding_model,
                            settings.embedding_dimensions,
                            image_ocr_hash,
                            CHUNKER_VERSION,
                            doc_id,
                        ),
                    )
                    cur.execute("DELETE FROM chunks WHERE doc_id=%s", (doc_id,))
                    updated += 1
                else:
                    cur.execute(
                        "INSERT INTO documents(title, source_path, source_type, content_hash, "
                        "embedding_model, embedding_dimensions, image_ocr_hash, chunker_version) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                        "RETURNING doc_id",
                        (
                            doc.title,
                            doc.source_path,
                            doc.source_type,
                            doc.content_hash,
                            settings.embedding_model,
                            settings.embedding_dimensions,
                            image_ocr_hash,
                            CHUNKER_VERSION,
                        ),
                    )
                    inserted_row = cur.fetchone()
                    assert inserted_row is not None
                    doc_id = inserted_row[0]
                    inserted += 1
                for index, ((heading, text, code_block_index), vector) in enumerate(
                    zip(parts, vectors, strict=True)
                ):
                    cur.execute(
                        "INSERT INTO chunks(doc_id, chunk_index, code_block_index, heading_path, "
                        "content, content_hash, embedding) VALUES (%s,%s,%s,%s,%s,%s,%s::vector)",
                        (
                            doc_id,
                            index,
                            code_block_index,
                            heading,
                            text,
                            hashlib.sha256(text.encode()).hexdigest(),
                            json.dumps(vector),
                        ),
                    )
    formatted_rejections = tuple(f"{doc.source_path}: {doc.reason}" for doc in rejected)
    return IngestReport(inserted, updated, skipped, formatted_rejections, tuple(image_ocr_failures))
