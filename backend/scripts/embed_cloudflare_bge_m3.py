"""Ultra-fast Resumable Bulk Vector Generator via Cloudflare Workers AI (`@cf/baai/bge-m3`).

Generates L2-normalized 1024-dim multilingual (Bangla + English) embeddings for all
clinical_chunks in parallel batches of 64, uploads via bulk `unnest()` into Supabase
`halfvec(1024)`, and builds a compact HNSW cosine index at the end.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import math
import os
import re
import sys
import time
from pathlib import Path

import asyncpg
import httpx

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("embed_cloudflare_bge_m3")

BACKEND_DIR = Path(__file__).resolve().parents[1]


def load_env_map() -> dict[str, str]:
    env_file = BACKEND_DIR / ".env"
    data: dict[str, str] = {}
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line.strip())
            if m:
                data[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return data


def l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    if norm <= 1e-12:
        return vec
    return [x / norm for x in vec]


async def embed_batch_cloudflare(
    client: httpx.AsyncClient,
    url: str,
    token: str,
    texts: list[str],
    sem: asyncio.Semaphore,
) -> list[list[float]]:
    async with sem:
        for attempt in range(5):
            try:
                resp = await client.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                    json={"text": texts},
                )
                if resp.status_code == 200:
                    data = resp.json()["result"]["data"]
                    if len(data) == len(texts):
                        return [l2_normalize([float(x) for x in v]) for v in data]
                    raise RuntimeError(f"Mismatched vector count: {len(data)} != {len(texts)}")
                if resp.status_code == 429 or resp.status_code >= 500:
                    wait_s = min(30, 2 ** (attempt + 1))
                    logger.warning(
                        "Cloudflare HTTP %s (attempt %d) — retrying in %ds: %s",
                        resp.status_code,
                        attempt + 1,
                        wait_s,
                        resp.text[:160],
                    )
                    await asyncio.sleep(wait_s)
                    continue
                raise RuntimeError(f"Cloudflare HTTP {resp.status_code}: {resp.text[:250]}")
            except httpx.HTTPError as exc:
                wait_s = min(20, 2 ** (attempt + 1))
                logger.warning("Network error (attempt %d): %s — retrying in %ds", attempt + 1, exc, wait_s)
                await asyncio.sleep(wait_s)
        raise RuntimeError("Failed batch after 5 attempts.")


async def run_bulk_embed(
    batch_size: int = 64,
    concurrency: int = 4,
    db_chunk_size: int = 512,
    limit: int | None = None,
) -> None:
    env = load_env_map()
    db_url = (os.getenv("DATABASE_URL") or env.get("DATABASE_URL", "")).replace(
        "postgresql+asyncpg://", "postgresql://", 1
    )
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID") or env.get("CLOUDFLARE_ACCOUNT_ID", "")
    api_token = os.getenv("CLOUDFLARE_API_TOKEN") or env.get("CLOUDFLARE_API_TOKEN", "")
    model = os.getenv("EMBEDDING_MODEL") or env.get("EMBEDDING_MODEL", "@cf/baai/bge-m3")

    if not db_url or not account_id or not api_token:
        raise ValueError("Missing DATABASE_URL, CLOUDFLARE_ACCOUNT_ID, or CLOUDFLARE_API_TOKEN.")

    cf_url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
    conn = await asyncpg.connect(db_url, statement_cache_size=0, timeout=60)
    sem = asyncio.Semaphore(concurrency)

    try:
        total_missing = int(
            await conn.fetchval("SELECT count(*) FROM clinical_chunks WHERE embedding IS NULL")
        )
        target = min(total_missing, limit) if limit else total_missing
        if target == 0:
            logger.info("All clinical_chunks already have embeddings!")
            return

        if target > 1000:
            logger.info("Dropping HNSW index before bulk upload for optimal speed & compact graph...")
            await conn.execute("DROP INDEX IF EXISTS clinical_chunks_embedding_hnsw_idx")

        logger.info(
            "Embedding %d chunks via Cloudflare %s (batch=%d, concurrency=%d)...",
            target,
            model,
            batch_size,
            concurrency,
        )
        t0 = time.perf_counter()
        processed = 0

        async with httpx.AsyncClient(timeout=45.0) as client:
            while processed < target:
                fetch_n = min(db_chunk_size, target - processed)
                rows = await conn.fetch(
                    """
                    SELECT c.id, c.content
                    FROM clinical_chunks c
                    LEFT JOIN (
                        SELECT generic_id, count(*) AS bcnt FROM brands GROUP BY generic_id
                    ) b ON b.generic_id = c.generic_id
                    WHERE c.embedding IS NULL
                    ORDER BY COALESCE(b.bcnt, 0) DESC, c.id ASC
                    LIMIT $1
                    """,
                    fetch_n,
                )
                if not rows:
                    break

                # Split into sub-batches of `batch_size` and embed concurrently
                sub_batches: list[tuple[list[int], list[str]]] = []
                for i in range(0, len(rows), batch_size):
                    part = rows[i : i + batch_size]
                    sub_batches.append(([int(r["id"]) for r in part], [str(r["content"]) for r in part]))

                embed_tasks = [
                    embed_batch_cloudflare(client, cf_url, api_token, texts, sem)
                    for _ids, texts in sub_batches
                ]
                results = await asyncio.gather(*embed_tasks)

                all_ids: list[int] = []
                all_vec_strs: list[str] = []
                for (ids, _texts), vecs in zip(sub_batches, results, strict=True):
                    for cid, vec in zip(ids, vecs, strict=True):
                        all_ids.append(cid)
                        all_vec_strs.append("[" + ",".join(f"{v:.5f}" for v in vec) + "]")

                await conn.execute(
                    """
                    UPDATE clinical_chunks AS c
                    SET embedding = v.emb::halfvec(1024)
                    FROM unnest($1::bigint[], $2::text[]) AS v(id, emb)
                    WHERE c.id = v.id
                    """,
                    all_ids,
                    all_vec_strs,
                )

                processed += len(all_ids)
                elapsed = time.perf_counter() - t0
                rate = processed / max(elapsed, 0.1)
                eta = (target - processed) / max(rate, 0.1)
                logger.info(
                    "Uploaded %d / %d (%.1f%%) | %.1f chunks/s | ETA: %.0fs",
                    processed,
                    target,
                    (processed / target) * 100.0,
                    rate,
                    eta,
                )

        logger.info("Building compact HNSW cosine index on halfvec(1024)...")
        t_idx = time.perf_counter()
        await conn.execute(
            """
            CREATE INDEX IF NOT EXISTS clinical_chunks_embedding_hnsw_idx
                ON clinical_chunks USING hnsw (embedding halfvec_cosine_ops)
                WITH (m = 16, ef_construction = 64)
            """
        )
        await conn.execute("ANALYZE clinical_chunks")
        logger.info("HNSW index built in %.1fs!", time.perf_counter() - t_idx)

        total_size = await conn.fetchval("SELECT pg_size_pretty(pg_database_size(current_database()))")
        chunks_size = await conn.fetchval(
            "SELECT pg_size_pretty(pg_total_relation_size('public.clinical_chunks'))"
        )
        logger.info(
            "SUCCESS! Embedded %d chunks in %.1fs | clinical_chunks=%s | Total Supabase DB=%s",
            processed,
            time.perf_counter() - t0,
            chunks_size,
            total_size,
        )
    finally:
        await conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Bulk embed clinical_chunks using Cloudflare @cf/baai/bge-m3")
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--db-chunk-size", type=int, default=512)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    asyncio.run(
        run_bulk_embed(
            batch_size=args.batch_size,
            concurrency=args.concurrency,
            db_chunk_size=args.db_chunk_size,
            limit=args.limit,
        )
    )


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    main()
