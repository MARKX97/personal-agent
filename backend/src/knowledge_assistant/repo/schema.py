"""数据库表结构与扩展。"""

from typing import Any

import psycopg

VECTOR_EXTENSION = "vector"


def ensure_extensions(conn: psycopg.Connection[Any]) -> None:
    """启用项目所需的扩展。可重复调用：已启用时不会重复创建。"""
    with conn.cursor() as cur:
        cur.execute(f"CREATE EXTENSION IF NOT EXISTS {VECTOR_EXTENSION}")


def ensure_tables(conn: psycopg.Connection[Any], embedding_model: str, dimensions: int) -> None:
    """创建或迁移文档与切块表；补齐旧记录的 embedding 配置。"""
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                doc_id BIGSERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                source_path TEXT NOT NULL UNIQUE,
                source_type TEXT NOT NULL CHECK (source_type IN ('yuque', 'github')),
                content_hash TEXT NOT NULL,
                version INTEGER NOT NULL DEFAULT 1,
                embedding_model TEXT,
                embedding_dimensions INTEGER,
                image_ocr_hash TEXT,
                synced_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        cur.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS embedding_model TEXT")
        cur.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS embedding_dimensions INTEGER")
        cur.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS image_ocr_hash TEXT")
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS chunks (
                chunk_id BIGSERIAL PRIMARY KEY,
                doc_id BIGINT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
                chunk_index INTEGER NOT NULL,
                heading_path TEXT NOT NULL,
                content TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                embedding vector({dimensions}) NOT NULL,
                UNIQUE (doc_id, chunk_index)
            )
        """)
        cur.execute(
            "SELECT format_type(a.atttypid, a.atttypmod) "
            "FROM pg_attribute a JOIN pg_class c ON a.attrelid=c.oid "
            "JOIN pg_namespace n ON c.relnamespace=n.oid "
            "WHERE c.relname='chunks' AND a.attname='embedding' "
            "AND n.nspname=current_schema() AND a.attnum > 0 AND NOT a.attisdropped"
        )
        vector_type = cur.fetchone()
        if vector_type and vector_type[0] != f"vector({dimensions})":
            raise ValueError(
                f"数据库向量列为 {vector_type[0]}，配置要求 vector({dimensions})；"
                "改变 embedding_dimensions 前需重建 chunks 向量列"
            )
        cur.execute(
            "UPDATE documents SET embedding_model=%s, embedding_dimensions=%s "
            "WHERE embedding_model IS NULL OR embedding_dimensions IS NULL",
            (embedding_model, dimensions),
        )
        cur.execute("ALTER TABLE documents ALTER COLUMN embedding_model SET NOT NULL")
        cur.execute("ALTER TABLE documents ALTER COLUMN embedding_dimensions SET NOT NULL")
