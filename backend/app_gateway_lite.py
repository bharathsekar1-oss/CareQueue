"""Unified ASGI entry point for single-process local development & lite VM profile.

In full microservices deployment (Docker Compose / Kubernetes), each service runs independently
via `services.<name>.main:app` behind Kong API Gateway.
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import func, select, text

from services.analytics.router import router as analytics_router
from services.auth.router import router as auth_router
from services.doctor.router import router as doctor_router
from services.notification.router import router as notification_router
from services.patient.router import router as patient_router
from services.prediction.router import router as prediction_router
from services.queue.router import router as queue_router
from shared.app_factory import create_service_app
from shared.bootstrap import bootstrap_system
from shared.config import get_settings
from shared.database import get_engine, get_session_factory, reset_engine
from shared.demo_seed import seed_demo_environment
from shared.models import Base, Hospital
from shared.redis_client import get_redis, reset_redis

logger = logging.getLogger("carequeue.gateway_lite")


async def _ensure_dev_environment() -> None:
    """In development ONLY: fall back to SQLite + memory Redis if Postgres/Redis are unreachable,
    create tables if needed, and auto-seed demo Chennai hospitals when empty.
    Never switches production to mock/SQLite.
    """
    settings = get_settings()
    if settings.environment.lower() != "development":
        async with get_session_factory()() as db:
            await bootstrap_system(db)
        return

    # 1. Verify Redis connectivity; fall back to memory:// in development if unreachable
    try:
        r = await get_redis()
        await r.ping()
    except Exception as exc:
        logger.warning("Redis unreachable in development (%s); falling back to memory://", exc)
        os.environ["REDIS_URL"] = "memory://"
        settings.redis_url = "memory://"
        reset_redis()

    # 2. Verify Database connectivity; fall back to local SQLite in development if Postgres unreachable
    if not settings.database_url.startswith("sqlite"):
        try:
            async with get_engine().connect() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception as exc:
            logger.warning("Database unreachable in development (%s); falling back to local SQLite", exc)
            sqlite_url = "sqlite+aiosqlite:///./carequeue_dev.db"
            os.environ["DATABASE_URL"] = sqlite_url
            settings.database_url = sqlite_url
            reset_engine()

    # 3. Ensure schema exists on SQLite in development (and add any new dev columns if missing)
    if settings.database_url.startswith("sqlite"):
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            cols = {row[1] for row in (await conn.execute(text("PRAGMA table_info(hospitals)"))).all()}
            if "data_source" not in cols:
                await conn.execute(text("ALTER TABLE hospitals ADD COLUMN data_source VARCHAR(64) NOT NULL DEFAULT 'overpass'"))
            if "verification_status" not in cols:
                await conn.execute(text("ALTER TABLE hospitals ADD COLUMN verification_status VARCHAR(32) NOT NULL DEFAULT 'unverified'"))
            if "is_demo" not in cols:
                await conn.execute(text("ALTER TABLE hospitals ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT 0"))
            if "google_place_id" not in cols:
                await conn.execute(text("ALTER TABLE hospitals ADD COLUMN google_place_id VARCHAR(255)"))
            if "is_active" not in cols:
                await conn.execute(text("ALTER TABLE hospitals ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1"))

    # 4. Bootstrap roles and auto-seed demo Chennai hospitals if empty
    async with get_session_factory()() as db:
        await bootstrap_system(db)
        hosp_count = (await db.execute(select(func.count(Hospital.id)))).scalar_one()

    if hosp_count == 0 or settings.demo_mode:
        info = await seed_demo_environment()
        logger.info("Demo Chennai environment ready: %s", info)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    await _ensure_dev_environment()
    yield


app = create_service_app(
    service_name="carequeue-lite",
    title="CareQueue Platform API (Unified Lite Profile)",
    lifespan=_lifespan,
)

for _router in (
    auth_router,
    patient_router,
    doctor_router,
    queue_router,
    prediction_router,
    notification_router,
    analytics_router,
):
    app.include_router(_router)
