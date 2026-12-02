
import math
import time
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, Response, status

from shared.config import get_settings
from shared.redis_client import get_redis
from shared.security import hash_ip


@dataclass
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    reset_after: int


async def check_rate_limit(
    key: str,
    limit: int,
    window_seconds: int,
) -> RateLimitResult:
    redis = await get_redis()
    now = int(time.time())
    bucket = now // window_seconds
    redis_key = f"rl:{key}:{bucket}"

    count = await redis.incr(redis_key)

    if count == 1:
        await redis.expire(redis_key, window_seconds + 2)

    ttl = await redis.ttl(redis_key)
    reset_after = max(
        1,
        ttl if ttl > 0 else window_seconds - (now % window_seconds),
    )

    remaining = max(0, limit - count)

    return RateLimitResult(
        allowed=count <= limit,
        limit=limit,
        remaining=remaining,
        reset_after=reset_after,
    )


def apply_rate_limit_headers(
    response: Response,
    result: RateLimitResult,
) -> None:
    response.headers["X-RateLimit-Limit"] = str(result.limit)
    response.headers["X-RateLimit-Remaining"] = str(result.remaining)
    response.headers["X-RateLimit-Reset"] = str(result.reset_after)


def client_ip_from_request(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")

    if forwarded:
        return forwarded.split(",")[0].strip()

    if request.client and request.client.host:
        return request.client.host

    return "unknown"


class RateLimitDependency:
    """Redis-backed rate limiting dependency supporting IP, user, and login scopes."""

    def __init__(
        self,
        scope: str,
        limit: int | None = None,
        window_seconds: int = 60,
        by_user: bool = False,
    ) -> None:
        self.scope = scope
        self.limit = limit
        self.window_seconds = window_seconds
        self.by_user = by_user

    async def __call__(
        self,
        request: Request,
        response: Response,
    ) -> RateLimitResult:
        settings = get_settings()

        effective_limit = self.limit

        if effective_limit is None:
            if self.scope == "login":
                effective_limit = settings.rate_limit_login_per_minute
            elif self.by_user:
                effective_limit = settings.rate_limit_auth_user_per_minute
            else:
                effective_limit = settings.rate_limit_public_per_minute

        user_id = getattr(request.state, "user_id", None)

        if self.by_user and user_id:
            identity = f"user:{user_id}"
        else:
            identity = f"ip:{hash_ip(client_ip_from_request(request))[:24]}"

        result = await check_rate_limit(
            f"{self.scope}:{identity}",
            effective_limit,
            self.window_seconds,
        )

        headers = {
            "X-RateLimit-Limit": str(result.limit),
            "X-RateLimit-Remaining": str(result.remaining),
            "X-RateLimit-Reset": str(result.reset_after),
        }

        request.state.rate_limit_headers = headers
        apply_rate_limit_headers(response, result)

        if not result.allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please retry later.",
                headers={
                    "Retry-After": str(result.reset_after),
                    "X-RateLimit-Limit": str(result.limit),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(result.reset_after),
                },
            )

        return result


async def acquire_global_provider_slot(
    provider_name: str,
    min_interval_seconds: float = 1.1,
) -> bool:
    """Global Redis-backed 1 req/s rate limiter for external APIs like Nominatim/OSRM."""

    redis = await get_redis()
    key = f"ext_slot:{provider_name}"
    ttl = max(1, math.ceil(min_interval_seconds))

    return bool(
        await redis.set(
            key,
            str(time.time()),
            ex=ttl,
            nx=True,
        )
    )
