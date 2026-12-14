"""agent_runs 表：每次问答的运行记录、token 用量和费用。"""

import json
from typing import Any

import psycopg

MAX_RUNS_LIMIT = 100


def ensure_runs_table(conn: psycopg.Connection[Any]) -> None:
    """创建 agent_runs 表。可重复调用：已存在时不会重复创建。"""
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS agent_runs (
                run_id BIGSERIAL PRIMARY KEY,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                question TEXT NOT NULL,
                history_turns INTEGER NOT NULL DEFAULT 0,
                answer TEXT NOT NULL,
                model TEXT NOT NULL,
                tool_calls JSONB NOT NULL,
                chunk_ids BIGINT[] NOT NULL,
                input_tokens INTEGER NOT NULL,
                cached_input_tokens INTEGER NOT NULL,
                output_tokens INTEGER NOT NULL,
                embedding_tokens INTEGER NOT NULL,
                cost NUMERIC(12, 6) NOT NULL,
                context_token_budget INTEGER NOT NULL,
                max_input_tokens INTEGER NOT NULL,
                trimmed_calls INTEGER NOT NULL
            )
        """)


def record_run(database_url: str, record: dict[str, Any]) -> int:
    """写入一条运行记录，返回 run_id。"""
    with psycopg.connect(database_url) as conn:
        ensure_runs_table(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO agent_runs (
                    question, history_turns, answer, model, tool_calls, chunk_ids,
                    input_tokens, cached_input_tokens, output_tokens, embedding_tokens,
                    cost, context_token_budget, max_input_tokens, trimmed_calls
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING run_id
                """,
                (
                    record["question"],
                    record["history_turns"],
                    record["answer"],
                    record["model"],
                    json.dumps(record["tool_calls"]),
                    record["chunk_ids"],
                    record["input_tokens"],
                    record["cached_input_tokens"],
                    record["output_tokens"],
                    record["embedding_tokens"],
                    record["cost"],
                    record["context_token_budget"],
                    record["max_input_tokens"],
                    record["trimmed_calls"],
                ),
            )
            row = cur.fetchone()
    if row is None:
        raise RuntimeError("写入 agent_runs 后没有返回 run_id")
    return int(row[0])


def list_runs(database_url: str, limit: int) -> list[dict[str, Any]]:
    """按时间倒序返回最近的若干条运行记录。"""
    if not 1 <= limit <= MAX_RUNS_LIMIT:
        raise ValueError(f"limit 必须在 1 到 {MAX_RUNS_LIMIT} 之间")
    with psycopg.connect(database_url) as conn:
        ensure_runs_table(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT run_id, created_at, question, history_turns, answer, model, tool_calls,
                       chunk_ids, input_tokens, cached_input_tokens, output_tokens,
                       embedding_tokens, cost, context_token_budget, max_input_tokens,
                       trimmed_calls
                FROM agent_runs ORDER BY run_id DESC LIMIT %s
                """,
                (limit,),
            )
            if cur.description is None:
                raise RuntimeError("查询 agent_runs 没有返回列信息")
            columns = [column.name for column in cur.description]
            return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]


def summarize_runs(database_url: str, days: int) -> dict[str, Any]:
    """汇总最近 days 个自然日（北京时间，包含今天）的问答次数、token 用量和费用。"""
    if days < 1:
        raise ValueError("days 必须大于 0")
    with psycopg.connect(database_url) as conn:
        ensure_runs_table(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT (created_at AT TIME ZONE 'Asia/Shanghai')::date AS day,
                       count(*), sum(input_tokens), sum(cached_input_tokens), sum(output_tokens),
                       sum(embedding_tokens), sum(cost)
                FROM agent_runs
                WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date
                      >= (now() AT TIME ZONE 'Asia/Shanghai')::date - %s
                GROUP BY 1 ORDER BY 1
                """,
                (days - 1,),
            )
            rows = cur.fetchall()
    by_day = [
        {
            "date": row[0].isoformat(),
            "runs": int(row[1]),
            "input_tokens": int(row[2]),
            "cached_input_tokens": int(row[3]),
            "output_tokens": int(row[4]),
            "embedding_tokens": int(row[5]),
            "cost": float(row[6]),
        }
        for row in rows
    ]
    return {
        "days": days,
        "runs": sum(day["runs"] for day in by_day),
        "input_tokens": sum(day["input_tokens"] for day in by_day),
        "cached_input_tokens": sum(day["cached_input_tokens"] for day in by_day),
        "output_tokens": sum(day["output_tokens"] for day in by_day),
        "embedding_tokens": sum(day["embedding_tokens"] for day in by_day),
        "cost": round(sum(day["cost"] for day in by_day), 6),
        "by_day": by_day,
    }


def check_runs_table(database_url: str) -> bool:
    """确认 agent_runs 表存在；不存在时创建（应用启动前运行 `make smoke` 的情况）。"""
    with psycopg.connect(database_url) as conn:
        ensure_runs_table(conn)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema = current_schema() AND table_name = 'agent_runs'"
            )
            return cur.fetchone() is not None
