from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from shared.config import get_settings
from shared.database import get_session_factory
from shared.logging_utils import configure_logging
from shared.redis_client import get_redis
from shared.telemetry import ObservabilityMiddleware, metrics_response


def create_service_app(
    *,
    service_name: str,
    title: str,
    version: str = "1.0.0",
    lifespan=None,
) -> FastAPI:
    settings = get_settings()
    configure_logging(service_name, settings.log_level)

    @asynccontextmanager
    async def _default_lifespan(_app: FastAPI):
        if lifespan is not None:
            async with lifespan(_app):
                yield
        else:
            yield

    app = FastAPI(title=title, version=version, lifespan=_default_lifespan)
    app.add_middleware(ObservabilityMiddleware, service_name=service_name)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["ops"])
    async def health():
        return {"status": "ok", "service": service_name}

    @app.get("/ready", tags=["ops"])
    async def ready():
        db_ok = False
        redis_ok = False
        try:
            async with get_session_factory()() as db:
                await db.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
        try:
            r = await get_redis()
            redis_ok = bool(await r.ping())
        except Exception:
            redis_ok = False
        status_str = "ready" if (db_ok and redis_ok) else "degraded"
        return {"status": status_str, "service": service_name, "db": db_ok, "redis": redis_ok}

    @app.get("/metrics", tags=["ops"])
    async def metrics():
        return metrics_response()

    return app
