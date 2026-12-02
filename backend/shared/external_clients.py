from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

import httpx

from shared.cache import cache_get_json, cache_set_json
from shared.circuit_breaker import get_circuit_breaker
from shared.config import get_settings
from shared.rate_limiter import acquire_global_provider_slot
from shared.telemetry import EXTERNAL_CALLS_TOTAL


def _user_agent() -> str:
    email = get_settings().osm_contact_email
    return f"CareQueue/1.0 (+https://carequeue.local; contact={email})"


async def fetch_overpass(query: str, max_retries: int = 3) -> dict[str, Any]:
    """Policy-safe Overpass client with User-Agent, 429/504 Retry-After exponential backoff, and circuit breaker."""
    settings = get_settings()
    breaker = get_circuit_breaker("overpass", failure_threshold=3, recovery_timeout_seconds=60)

    async def _call() -> dict[str, Any]:
        delay = 2.0
        for attempt in range(max_retries + 1):
            async with httpx.AsyncClient(timeout=130.0) as client:
                resp = await client.post(
                    settings.overpass_api_url,
                    data={"data": query},
                    headers={"User-Agent": _user_agent()},
                )
            if resp.status_code in (429, 504):
                EXTERNAL_CALLS_TOTAL.labels("overpass", f"http_{resp.status_code}").inc()
                if attempt >= max_retries:
                    resp.raise_for_status()
                retry_after = resp.headers.get("Retry-After")
                wait_s = float(retry_after) if retry_after and retry_after.isdigit() else delay
                await asyncio.sleep(min(wait_s, 30.0))
                delay *= 2
                continue
            resp.raise_for_status()
            EXTERNAL_CALLS_TOTAL.labels("overpass", "success").inc()
            return resp.json()
        raise RuntimeError("Overpass retries exhausted")

    return await breaker.call(_call)


async def geocode_nominatim(query: str) -> list[dict[str, Any]]:
    """Explicit-submit Nominatim search with global 1 req/s limiter, long-TTL Redis cache, and graceful fallback."""
    cleaned = query.strip()
    if len(cleaned) < 2:
        return []

    cache_key = f"nominatim:{hashlib.sha256(cleaned.lower().encode('utf-8')).hexdigest()}"
    cached = await cache_get_json(cache_key)
    if cached is not None:
        EXTERNAL_CALLS_TOTAL.labels("nominatim", "cache_hit").inc()
        return cached

    if not await acquire_global_provider_slot("nominatim", min_interval_seconds=1.1):
        EXTERNAL_CALLS_TOTAL.labels("nominatim", "rate_limited_local").inc()
        return []

    settings = get_settings()
    breaker = get_circuit_breaker("nominatim", failure_threshold=4, recovery_timeout_seconds=30)

    async def _call() -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                settings.nominatim_api_url,
                params={"q": cleaned, "format": "json", "limit": 5, "countrycodes": "in"},
                headers={"User-Agent": _user_agent()},
            )
            resp.raise_for_status()
            data = resp.json()
            results = [
                {
                    "display_name": item.get("display_name", ""),
                    "lat": float(item["lat"]),
                    "lon": float(item["lon"]),
                }
                for item in data
                if "lat" in item and "lon" in item
            ]
            await cache_set_json(cache_key, results, ttl_seconds=86400)
            EXTERNAL_CALLS_TOTAL.labels("nominatim", "success").inc()
            return results

    def _fallback(_exc: Exception) -> list[dict[str, Any]]:
        EXTERNAL_CALLS_TOTAL.labels("nominatim", "fallback").inc()
        return []

    return await breaker.call(_call, fallback=_fallback)


async def fetch_osrm_eta_minutes(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
) -> dict[str, Any] | None:
    """Optional OSRM road ETA behind global 1 req/s limiter, cache, and circuit breaker."""
    settings = get_settings()
    if not settings.osrm_enabled or not settings.osrm_api_url:
        return None

    rounded_key = f"osrm:{round(origin_lat,3)}:{round(origin_lon,3)}:{round(dest_lat,3)}:{round(dest_lon,3)}"
    cached = await cache_get_json(rounded_key)
    if cached is not None:
        EXTERNAL_CALLS_TOTAL.labels("osrm", "cache_hit").inc()
        return cached

    if not await acquire_global_provider_slot("osrm", min_interval_seconds=1.1):
        return None

    breaker = get_circuit_breaker("osrm", failure_threshold=3, recovery_timeout_seconds=45)

    async def _call() -> dict[str, Any] | None:
        url = f"{settings.osrm_api_url.rstrip('/')}/route/v1/driving/{origin_lon},{origin_lat};{dest_lon},{dest_lat}"
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get(url, params={"overview": "false"}, headers={"User-Agent": _user_agent()})
            resp.raise_for_status()
            payload = resp.json()
            routes = payload.get("routes") or []
            if not routes:
                return None
            out = {
                "duration_minutes": round(float(routes[0]["duration"]) / 60.0, 1),
                "distance_km": round(float(routes[0]["distance"]) / 1000.0, 2),
                "source": "osrm",
            }
            await cache_set_json(rounded_key, out, ttl_seconds=600)
            EXTERNAL_CALLS_TOTAL.labels("osrm", "success").inc()
            return out

    return await breaker.call(_call, fallback=lambda _exc: None)
