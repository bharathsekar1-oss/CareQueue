from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from shared.redis_client import get_redis


async def cache_get_json(key: str) -> Any | None:
    redis = await get_redis()
    raw = await redis.get(f"cache:{key}")
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


async def cache_set_json(key: str, value: Any, ttl_seconds: int = 120) -> None:
    redis = await get_redis()
    await redis.set(f"cache:{key}", json.dumps(value, default=str), ex=ttl_seconds)


async def cache_invalidate(*keys: str) -> None:
    if not keys:
        return
    redis = await get_redis()
    prefixed = [f"cache:{k}" for k in keys]
    await redis.delete(*prefixed)


async def cache_invalidate_prefix(prefix: str) -> int:
    redis = await get_redis()
    matched = await redis.keys(f"cache:{prefix}*")
    if not matched:
        return 0
    return await redis.delete(*matched)


async def cache_aside(key: str, ttl_seconds: int, loader: Callable[[], Awaitable[Any]]) -> tuple[Any, bool]:
    """Cache-aside helper returning (value, cache_hit)."""
    cached = await cache_get_json(key)
    if cached is not None:
        return cached, True
    fresh = await loader()
    await cache_set_json(key, fresh, ttl_seconds=ttl_seconds)
    return fresh, False
