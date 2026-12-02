from __future__ import annotations

import pytest

from shared.cache import cache_aside, cache_invalidate
from shared.circuit_breaker import CircuitBreaker, CircuitBreakerOpenError, CircuitState


@pytest.mark.asyncio
async def test_login_rate_limiting_returns_429_and_headers(client):
    # Configured RATE_LIMIT_LOGIN_PER_MINUTE=5
    for idx in range(5):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": "WrongPassword!"},
        )
        assert resp.status_code == 401
        assert resp.headers.get("X-RateLimit-Limit") == "5"
        assert resp.headers.get("X-RateLimit-Remaining") == str(4 - idx)

    blocked = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword!"},
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


@pytest.mark.asyncio
async def test_redis_cache_aside_and_invalidation(test_app):
    calls = 0

    async def loader():
        nonlocal calls
        calls += 1
        return {"count": 42, "call": calls}

    v1, hit1 = await cache_aside("test:dept", ttl_seconds=60, loader=loader)
    assert hit1 is False
    assert v1["call"] == 1

    v2, hit2 = await cache_aside("test:dept", ttl_seconds=60, loader=loader)
    assert hit2 is True
    assert v2["call"] == 1

    await cache_invalidate("test:dept")
    v3, hit3 = await cache_aside("test:dept", ttl_seconds=60, loader=loader)
    assert hit3 is False
    assert v3["call"] == 2


@pytest.mark.asyncio
async def test_circuit_breaker_transitions_and_fallback():
    cb = CircuitBreaker("test-downstream", failure_threshold=2, recovery_timeout_seconds=1)
    assert cb.state == CircuitState.CLOSED

    async def failing():
        raise RuntimeError("downstream unreachable")

    with pytest.raises(RuntimeError):
        await cb.call(failing)
    with pytest.raises(RuntimeError):
        await cb.call(failing)

    assert cb.state == CircuitState.OPEN

    # Open circuit rejects without calling func and invokes fallback
    fallback_res = await cb.call(failing, fallback=lambda _exc: {"method": "baseline", "fallback": True})
    assert fallback_res["fallback"] is True

    with pytest.raises(CircuitBreakerOpenError):
        await cb.call(failing)
