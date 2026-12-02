from __future__ import annotations

import asyncio
import fnmatch
import time
from collections import defaultdict, deque
from typing import Any

import redis.asyncio as aioredis

from shared.config import get_settings


class InMemoryRedis:
    """Async Redis-compatible store used exclusively when REDIS_URL=memory:// in isolated unit tests."""

    def __init__(self) -> None:
        self._kv: dict[str, tuple[Any, float | None]] = {}
        self._streams: dict[str, list[tuple[str, dict[str, str]]]] = defaultdict(list)
        self._pubsub_channels: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._lock = asyncio.Lock()
        self._seq = 0

    def _purge_if_expired(self, key: str) -> None:
        item = self._kv.get(key)
        if item is not None:
            _, exp = item
            if exp is not None and time.time() >= exp:
                self._kv.pop(key, None)

    async def get(self, key: str) -> str | None:
        self._purge_if_expired(key)
        item = self._kv.get(key)
        return None if item is None else str(item[0])

    async def set(self, key: str, value: Any, ex: int | None = None, nx: bool = False) -> bool:
        self._purge_if_expired(key)
        if nx and key in self._kv:
            return False
        exp = (time.time() + ex) if ex is not None else None
        self._kv[key] = (str(value), exp)
        return True

    async def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            if self._kv.pop(key, None) is not None:
                removed += 1
        return removed

    async def incr(self, key: str) -> int:
        async with self._lock:
            self._purge_if_expired(key)
            item = self._kv.get(key)
            cur = int(item[0]) if item is not None else 0
            exp = item[1] if item is not None else None
            cur += 1
            self._kv[key] = (str(cur), exp)
            return cur

    async def expire(self, key: str, seconds: int) -> bool:
        self._purge_if_expired(key)
        if key not in self._kv:
            return False
        val, _ = self._kv[key]
        self._kv[key] = (val, time.time() + seconds)
        return True

    async def ttl(self, key: str) -> int:
        self._purge_if_expired(key)
        item = self._kv.get(key)
        if item is None:
            return -2
        if item[1] is None:
            return -1
        return max(0, int(item[1] - time.time()))

    async def keys(self, pattern: str = "*") -> list[str]:
        now = time.time()
        expired = [k for k, (_, exp) in self._kv.items() if exp is not None and now >= exp]
        for k in expired:
            self._kv.pop(k, None)
        return [k for k in self._kv if fnmatch.fnmatch(k, pattern)]

    async def publish(self, channel: str, message: str) -> int:
        subs = list(self._pubsub_channels.get(channel, ()))
        for q in subs:
            await q.put({"type": "message", "channel": channel, "data": message})
        return len(subs)

    def pubsub(self):
        return _InMemoryPubSub(self)

    async def xadd(self, name: str, fields: dict[str, Any], maxlen: int | None = None) -> str:
        self._seq += 1
        entry_id = f"{int(time.time() * 1000)}-{self._seq}"
        str_fields = {str(k): str(v) for k, v in fields.items()}
        self._streams[name].append((entry_id, str_fields))
        if maxlen is not None and len(self._streams[name]) > maxlen:
            self._streams[name] = self._streams[name][-maxlen:]
        return entry_id

    async def xrange(self, name: str, min: str = "-", max: str = "+", count: int | None = None):
        items = self._streams.get(name, [])
        return items[:count] if count else list(items)

    async def ping(self) -> bool:
        return True

    async def close(self) -> None:
        return None


class _InMemoryPubSub:
    def __init__(self, store: InMemoryRedis) -> None:
        self._store = store
        self._queue: asyncio.Queue = asyncio.Queue()
        self._channels: set[str] = set()

    async def subscribe(self, *channels: str) -> None:
        for ch in channels:
            self._channels.add(ch)
            self._store._pubsub_channels[ch].add(self._queue)

    async def unsubscribe(self, *channels: str) -> None:
        for ch in channels:
            self._channels.discard(ch)
            self._store._pubsub_channels[ch].discard(self._queue)

    async def get_message(self, ignore_subscribe_messages: bool = True, timeout: float = 0.1):
        try:
            return await asyncio.wait_for(self._queue.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    async def close(self) -> None:
        await self.unsubscribe(*list(self._channels))


_redis_client: aioredis.Redis | InMemoryRedis | None = None


async def get_redis() -> aioredis.Redis | InMemoryRedis:
    global _redis_client
    if _redis_client is None:
        url = get_settings().redis_url
        if url.startswith("memory://"):
            _redis_client = InMemoryRedis()
        else:
            _redis_client = aioredis.from_url(url, encoding="utf-8", decode_responses=True)
    return _redis_client


def reset_redis() -> None:
    global _redis_client
    _redis_client = None
