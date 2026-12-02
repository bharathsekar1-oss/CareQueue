from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from enum import Enum
from typing import Any, TypeVar

import httpx

from shared.config import get_settings
from shared.logging_utils import correlation_id_ctx

T = TypeVar("T")


class CircuitState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitBreakerOpenError(RuntimeError):
    """Raised when the circuit is OPEN and no fallback was supplied."""


class CircuitBreaker:
    """Async circuit breaker supporting CLOSED, OPEN, HALF_OPEN, thresholds, recovery timeout, and fallbacks."""

    def __init__(
        self,
        name: str,
        failure_threshold: int | None = None,
        recovery_timeout_seconds: int | None = None,
        half_open_max_calls: int = 1,
    ) -> None:
        settings = get_settings()
        self.name = name
        self.failure_threshold = failure_threshold or settings.circuit_breaker_failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds or settings.circuit_breaker_recovery_timeout_seconds
        self.half_open_max_calls = half_open_max_calls

        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._opened_at: float | None = None
        self._half_open_calls = 0
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        if self._state == CircuitState.OPEN and self._opened_at is not None:
            if (time.monotonic() - self._opened_at) >= self.recovery_timeout_seconds:
                return CircuitState.HALF_OPEN
        return self._state

    async def call(
        self,
        func: Callable[[], Awaitable[T]],
        fallback: Callable[[Exception], Awaitable[T] | T] | None = None,
    ) -> T:
        async with self._lock:
            current_state = self.state
            if current_state == CircuitState.HALF_OPEN and self._state == CircuitState.OPEN:
                self._state = CircuitState.HALF_OPEN
                self._half_open_calls = 0

            if self._state == CircuitState.OPEN:
                err = CircuitBreakerOpenError(f"Circuit breaker '{self.name}' is OPEN")
                if fallback is not None:
                    res = fallback(err)
                    return await res if asyncio.iscoroutine(res) else res
                raise err

            if self._state == CircuitState.HALF_OPEN:
                if self._half_open_calls >= self.half_open_max_calls:
                    err = CircuitBreakerOpenError(f"Circuit breaker '{self.name}' HALF_OPEN limit reached")
                    if fallback is not None:
                        res = fallback(err)
                        return await res if asyncio.iscoroutine(res) else res
                    raise err
                self._half_open_calls += 1

        try:
            result = await func()
        except Exception as exc:
            await self._record_failure()
            if fallback is not None:
                res = fallback(exc)
                return await res if asyncio.iscoroutine(res) else res
            raise

        await self._record_success()
        return result

    async def _record_failure(self) -> None:
        async with self._lock:
            self._failure_count += 1
            if self._state == CircuitState.HALF_OPEN or self._failure_count >= self.failure_threshold:
                self._state = CircuitState.OPEN
                self._opened_at = time.monotonic()

    async def _record_success(self) -> None:
        async with self._lock:
            self._failure_count = 0
            self._state = CircuitState.CLOSED
            self._opened_at = None
            self._half_open_calls = 0

    def reset(self) -> None:
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._opened_at = None
        self._half_open_calls = 0


_breakers: dict[str, CircuitBreaker] = {}


def get_circuit_breaker(
    name: str,
    failure_threshold: int | None = None,
    recovery_timeout_seconds: int | None = None,
) -> CircuitBreaker:
    if name not in _breakers:
        _breakers[name] = CircuitBreaker(
            name=name,
            failure_threshold=failure_threshold,
            recovery_timeout_seconds=recovery_timeout_seconds,
        )
    return _breakers[name]


class ResilientHttpClient:
    """Service-to-service HTTP client protected by a circuit breaker and correlation ID propagation."""

    def __init__(self, service_name: str, base_url: str, timeout: float | None = None) -> None:
        self.service_name = service_name
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout or get_settings().http_client_timeout_seconds
        self.breaker = get_circuit_breaker(service_name)

    async def post_json(
        self,
        path: str,
        payload: dict[str, Any],
        fallback: Callable[[Exception], Awaitable[dict[str, Any]] | dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        async def _do_call() -> dict[str, Any]:
            headers = {"X-Request-ID": correlation_id_ctx.get("-")}
            async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout) as client:
                resp = await client.post(path, json=payload, headers=headers)
                resp.raise_for_status()
                return resp.json()

        return await self.breaker.call(_do_call, fallback=fallback)
