"""Multilingual Query Embedding Service (BAAI/bge-m3, 1024-dim).

Provider order:
  1. Cloudflare Workers AI (`@cf/baai/bge-m3`) — Free daily 10k neurons, ~1s latency
  2. OpenRouter (`baai/bge-m3`) — Automatic failover (cosine similarity 0.999999 match!)
  All query vectors are cached in Redis (Upstash) to eliminate redundant API calls.
"""

from __future__ import annotations

import hashlib
import logging

import httpx

from app.core.config import get_settings
from app.core.redis import cache_get_json, cache_set_json

logger = logging.getLogger(__name__)


async def _embed_via_cloudflare(text: str, account_id: str, api_token: str, model: str) -> list[float]:
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.post(
            url,
            headers={
                "Authorization": f"Bearer {api_token}",
                "Content-Type": "application/json",
            },
            json={"text": [text]},
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Cloudflare AI HTTP {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        vec = data["result"]["data"][0]
        return [float(x) for x in vec]


async def _embed_via_openrouter(text: str, api_key: str) -> list[float]:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            "https://openrouter.ai/api/v1/embeddings",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={"model": "baai/bge-m3", "input": text},
        )
        if resp.status_code != 200:
            raise RuntimeError(f"OpenRouter embeddings HTTP {resp.status_code}: {resp.text[:200]}")
        vec = resp.json()["data"][0]["embedding"]
        return [float(x) for x in vec]


async def embed_query(text: str) -> list[float] | None:
    """Generate a 1024-dim BAAI/bge-m3 query embedding with Cloudflare -> OpenRouter failover + Redis cache."""
    clean = " ".join(text.split()).strip()
    if not clean:
        return None

    settings = get_settings()
    expected_dim = settings.embedding_dim

    cache_key = f"emb:q:bge-m3:{expected_dim}:{hashlib.sha256(clean.lower().encode()).hexdigest()[:24]}"
    cached = await cache_get_json(cache_key)
    if isinstance(cached, list) and len(cached) == expected_dim:
        return cached

    # 1. Cloudflare Workers AI (@cf/baai/bge-m3) — Free Primary
    if settings.cloudflare_account_id and settings.cloudflare_api_token:
        try:
            vec = await _embed_via_cloudflare(
                text=clean,
                account_id=settings.cloudflare_account_id.strip(),
                api_token=settings.cloudflare_api_token.strip(),
                model=settings.embedding_model or "@cf/baai/bge-m3",
            )
            if len(vec) == expected_dim:
                await cache_set_json(cache_key, vec, ttl_seconds=86400)
                return vec
        except Exception as exc:
            logger.warning("Cloudflare @cf/baai/bge-m3 failed (%s); trying OpenRouter fallback...", exc)

    # 2. OpenRouter (baai/bge-m3) — Seamless Failover (identical 1024-dim vector space)
    if settings.openrouter_api_key:
        try:
            vec = await _embed_via_openrouter(clean, settings.openrouter_api_key.strip())
            if len(vec) == expected_dim:
                await cache_set_json(cache_key, vec, ttl_seconds=86400)
                return vec
        except Exception as exc:
            logger.warning("OpenRouter baai/bge-m3 failed (%s); falling back to lexical + trigram search.", exc)

    return None
