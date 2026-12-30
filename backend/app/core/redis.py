import json
import logging
import time
from typing import Any

from redis.asyncio import Redis

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_redis_client: Redis | None = None

# Bounded in-memory fallback rate limiter & concurrency tracker when Redis is unavailable
_MEM_MAX_KEYS = 10_000
_mem_rate_limits: dict[str, tuple[int, float]] = {}
_mem_concurrency: dict[str, tuple[int, float]] = {}


def _prune_expired(store: dict[str, tuple[int, float]], now: float) -> None:
    if len(store) < _MEM_MAX_KEYS:
        return
    expired = [k for k, (_, exp) in store.items() if exp <= now]
    for k in expired:
        store.pop(k, None)
    if len(store) >= _MEM_MAX_KEYS:
        # Evict oldest quarter to stay strictly bounded in RAM
        for k in list(store.keys())[: _MEM_MAX_KEYS // 4]:
            store.pop(k, None)


def _memory_check_rate_limit(
    key: str, max_requests: int, window_seconds: int
) -> tuple[bool, int, int]:
    now = time.monotonic()
    _prune_expired(_mem_rate_limits, now)
    entry = _mem_rate_limits.get(key)
    if entry is None or entry[1] <= now:
        count = 1
        expires_at = now + window_seconds
    else:
        count = entry[0] + 1
        expires_at = entry[1]
    _mem_rate_limits[key] = (count, expires_at)
    allowed = count <= max_requests
    remaining = max(0, max_requests - count)
    retry_after = max(1, int(expires_at - now))
    return allowed, remaining, retry_after


async def init_redis() -> Redis | None:
    global _redis_client
    settings = get_settings()
    try:
        client = Redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=8,
            socket_timeout=8,
            retry_on_timeout=True,
        )
        await client.ping()
        _redis_client = client
        logger.info("Connected to Redis successfully.")
        return client
    except Exception as exc:
        logger.warning("Redis unavailable (%s). Using bounded in-memory fallback.", exc)
        _redis_client = None
        return None


async def close_redis() -> None:
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None


def get_redis() -> Redis | None:
    return _redis_client


async def cache_get_json(key: str) -> Any | None:
    if _redis_client is None:
        return None
    try:
        raw = await _redis_client.get(key)
        return json.loads(raw) if raw else None
    except Exception:
        return None


async def cache_set_json(key: str, value: Any, ttl_seconds: int = 300) -> None:
    if _redis_client is None:
        return
    try:
        await _redis_client.set(key, json.dumps(value, default=str), ex=ttl_seconds)
    except Exception:
        pass


async def check_rate_limit(
    key: str, max_requests: int, window_seconds: int
) -> tuple[bool, int, int]:
    """Fixed-window Redis rate limiter with bounded in-memory fallback.

    Returns (allowed, remaining, retry_after_seconds).
    """
    if _redis_client is None:
        return _memory_check_rate_limit(key, max_requests, window_seconds)
    try:
        pipe = _redis_client.pipeline()
        pipe.incr(key)
        pipe.expire(key, window_seconds, nx=True)
        pipe.ttl(key)
        count, _, ttl = await pipe.execute()
        count_int = int(count)
        allowed = count_int <= max_requests
        remaining = max(0, max_requests - count_int)
        retry_after = max(1, int(ttl) if ttl and int(ttl) > 0 else window_seconds)
        return allowed, remaining, retry_after
    except Exception:
        return _memory_check_rate_limit(key, max_requests, window_seconds)


async def acquire_concurrency_slot(
    key: str, max_concurrent: int, ttl_seconds: int = 120
) -> bool:
    """Acquire an active stream concurrency slot (Redis with in-memory fallback)."""
    if _redis_client is not None:
        try:
            pipe = _redis_client.pipeline()
            pipe.incr(key)
            pipe.expire(key, ttl_seconds)
            count, _ = await pipe.execute()
            if int(count) > max_concurrent:
                await _redis_client.decr(key)
                return False
            return True
        except Exception:
            pass

    now = time.monotonic()
    _prune_expired(_mem_concurrency, now)
    entry = _mem_concurrency.get(key)
    cur = 0 if (entry is None or entry[1] <= now) else entry[0]
    if cur >= max_concurrent:
        return False
    _mem_concurrency[key] = (cur + 1, now + ttl_seconds)
    return True


async def release_concurrency_slot(key: str) -> None:
    """Release an active stream concurrency slot cleanly."""
    if _redis_client is not None:
        try:
            val = await _redis_client.decr(key)
            if int(val) <= 0:
                await _redis_client.delete(key)
            return
        except Exception:
            pass

    now = time.monotonic()
    entry = _mem_concurrency.get(key)
    if entry is not None:
        nxt = entry[0] - 1
        if nxt <= 0 or entry[1] <= now:
            _mem_concurrency.pop(key, None)
        else:
            _mem_concurrency[key] = (nxt, entry[1])
