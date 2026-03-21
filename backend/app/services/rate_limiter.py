"""
rate_limiter.py — Centralised sliding-window rate limiter for Skill-Flow-AI.

Strategy:
  • In-process (default): works on single-instance Render deploys with no extra deps.
  • Redis (optional): set REDIS_URL in env to share limits across multiple instances.
    Falls back to in-process silently if Redis connection fails.

Named buckets defined in LIMITS dict let each endpoint carry its own cap.
IP-based fallback is used for unauthenticated callers.
"""

import asyncio
import logging
import time
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException, Request

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Limit definitions  (requests per 60-second sliding window)
# ---------------------------------------------------------------------------
LIMITS: Dict[str, int] = {
    "chat":     10,
    "analyze":   5,
    "insights": 20,
    "skills":    3,
    "default":  30,
    # IP-based limits for unauthenticated callers
    "ip_default": 20,
    "ip_chat":     5,
    "ip_insights": 10,
}

_WINDOW_SECS = 60

# ---------------------------------------------------------------------------
# In-process store  — {key: [timestamp, ...]}
# Key format: "{bucket}:{user_id_or_ip}"
# ---------------------------------------------------------------------------
_store: Dict[str, List[float]] = {}
_store_lock = asyncio.Lock()

# ---------------------------------------------------------------------------
# Optional Redis store
# ---------------------------------------------------------------------------
_redis: Optional[object] = None   # will hold redis.asyncio.Redis if available
_redis_ok = False


async def _init_redis(url: str) -> None:
    """Try to connect to Redis. Silently sets _redis_ok=False on failure."""
    global _redis, _redis_ok
    try:
        import redis.asyncio as aioredis          # type: ignore
        client = aioredis.from_url(url, encoding="utf-8", decode_responses=True)
        await client.ping()
        _redis = client
        _redis_ok = True
        logger.info("Rate limiter: Redis backend connected (%s)", url)
    except Exception as exc:
        _redis = None
        _redis_ok = False
        logger.warning("Rate limiter: Redis unavailable (%s) — using in-process store", exc)


async def init(redis_url: Optional[str] = None) -> None:
    """Call once at startup (from main.py lifespan or startup event)."""
    if redis_url:
        await _init_redis(redis_url)
    else:
        logger.info("Rate limiter: using in-process sliding-window store")


# ---------------------------------------------------------------------------
# Core sliding-window check
# ---------------------------------------------------------------------------

async def _check_in_process(key: str, limit: int) -> Tuple[int, int]:
    """
    In-process sliding-window.
    Returns (remaining, retry_after_secs).
    Raises HTTPException 429 when exceeded.
    """
    now = time.time()
    cutoff = now - _WINDOW_SECS

    async with _store_lock:
        timestamps = _store.get(key, [])
        # Evict expired entries
        timestamps = [t for t in timestamps if t > cutoff]
        count = len(timestamps)

        if count >= limit:
            oldest = timestamps[0]
            retry_after = int(_WINDOW_SECS - (now - oldest)) + 1
            asyncio.create_task(_record_rate_limit(key))
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded. Retry after {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )

        timestamps.append(now)
        _store[key] = timestamps
        return limit - count - 1, 0


async def _check_redis(key: str, limit: int) -> Tuple[int, int]:
    """
    Redis sliding-window using a sorted set per key.
    Falls back to in-process if Redis fails mid-request.
    """
    try:
        now = time.time()
        cutoff = now - _WINDOW_SECS
        pipe = _redis.pipeline()       # type: ignore[union-attr]
        pipe.zremrangebyscore(key, 0, cutoff)
        pipe.zadd(key, {str(now): now})
        pipe.zcard(key)
        pipe.expire(key, _WINDOW_SECS + 5)
        results = await pipe.execute()
        count: int = results[2]

        if count > limit:
            oldest_raw = await _redis.zrange(key, 0, 0, withscores=True)  # type: ignore[union-attr]
            retry_after = 1
            if oldest_raw:
                oldest_ts = oldest_raw[0][1]
                retry_after = max(1, int(_WINDOW_SECS - (now - oldest_ts)) + 1)
            asyncio.create_task(_record_rate_limit(key))
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded. Retry after {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )

        return limit - count, 0

    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Redis rate-limit check failed (%s) — falling back to in-process", exc)
        return await _check_in_process(key, limit)


async def _check(key: str, limit: int) -> None:
    if _redis_ok:
        await _check_redis(key, limit)
    else:
        await _check_in_process(key, limit)


async def _record_rate_limit(key: str) -> None:
    """Fire-and-forget: push a rate-limit hit to the metrics module."""
    try:
        from app.services import metrics  # lazy import avoids circular dep
        bucket = key.split(":")[0]        # e.g. "chat:user_abc" → "chat"
        await metrics.record_rate_limited(bucket)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def check_rate_limit(bucket: str, user_id: str) -> None:
    """
    Synchronous-friendly wrapper — call with await from async routes.

    Usage:
        from app.services.rate_limiter import check_rate_limit
        ...
        await check_rate_limit("chat", user["user_id"])
    """
    # Returns coroutine — caller must await it.
    limit = LIMITS.get(bucket, LIMITS["default"])
    key = f"{bucket}:{user_id}"
    return _check(key, limit)   # type: ignore[return-value]


def check_ip_rate_limit(bucket: str, request: Request) -> None:
    """
    IP-based rate limit for unauthenticated or anonymous callers.

    Extracts client IP from X-Forwarded-For (Render/Vercel proxy) or
    falls back to request.client.host.
    """
    ip = _extract_ip(request)
    ip_bucket = f"ip_{bucket}" if f"ip_{bucket}" in LIMITS else "ip_default"
    limit = LIMITS[ip_bucket]
    key = f"{ip_bucket}:{ip}"
    return _check(key, limit)   # type: ignore[return-value]


def _extract_ip(request: Request) -> str:
    """Return the real client IP, honouring reverse-proxy headers."""
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    if forwarded_for:
        # X-Forwarded-For: client, proxy1, proxy2
        return forwarded_for.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
