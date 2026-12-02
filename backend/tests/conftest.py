from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


@pytest_asyncio.fixture(scope="function")
async def test_app(tmp_path: Path):
    db_file = tmp_path / "test_carequeue.db"
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    os.environ["DATABASE_SYNC_URL"] = f"sqlite:///{db_file.as_posix()}"
    os.environ["REDIS_URL"] = "memory://"
    os.environ["JWT_SECRET_KEY"] = "test-secret-key-with-at-least-32-characters-12345"
    os.environ["BOOTSTRAP_SUPER_ADMIN_EMAIL"] = "superadmin@carequeue.test"
    os.environ["BOOTSTRAP_SUPER_ADMIN_PASSWORD"] = "SuperAdmin#2026"
    os.environ["DEMO_SHARED_DOCTOR_PASSWORD"] = "TestSharedDoctor#2026"
    os.environ["DEMO_HOSPITAL_ADMIN_PASSWORD"] = "TestHospAdmin#2026"
    os.environ["DEMO_PRIMARY_DOCTOR_PASSWORD"] = "TestPrimaryDoctor#2026"
    os.environ["DEMO_RECEPTIONIST_PASSWORD"] = "TestReceptionist#2026"
    os.environ["DEMO_PATIENT_PASSWORD"] = "TestPatient#2026"
    os.environ["RATE_LIMIT_LOGIN_PER_MINUTE"] = "5"
    os.environ["RATE_LIMIT_PUBLIC_PER_MINUTE"] = "60"
    # Ensure no Google API key in tests (graceful degradation path)
    os.environ.pop("GOOGLE_MAPS_API_KEY", None)
    os.environ.pop("GOOGLE_MAPS_BROWSER_API_KEY", None)

    from shared.config import get_settings
    import shared.models  # noqa: F401 - register all tables on Base.metadata before create_all
    from shared.database import Base, get_engine, reset_engine
    from shared.redis_client import reset_redis

    get_settings.cache_clear()
    reset_engine()
    reset_redis()

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    from app_gateway_lite import app
    from shared.bootstrap import bootstrap_system
    from shared.database import get_session_factory

    async with get_session_factory()() as db:
        await bootstrap_system(db)

    yield app

    await engine.dispose()
    reset_engine()
    reset_redis()


@pytest_asyncio.fixture
async def client(test_app):
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


# ---------------------------------------------------------------------------
# Shared fixtures for hospital/patient data
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def seeded(client: AsyncClient):
    """Seed the demo environment and return seed info dict."""
    from shared.demo_seed import seed_demo_environment
    info = await seed_demo_environment()
    return info


@pytest_asyncio.fixture
async def pilot_hospital_id(seeded) -> str:
    return seeded["hospital_id"]


@pytest_asyncio.fixture
async def pilot_dept_id(seeded) -> str:
    return seeded["general_dept_id"]


@pytest_asyncio.fixture
async def second_dept_id(seeded, pilot_hospital_id: str, client: AsyncClient) -> str:
    """Return the second department's ID at the pilot hospital (for cross-dept booking tests)."""
    resp = await client.get(f"/api/v1/hospitals/{pilot_hospital_id}")
    depts = resp.json().get("departments", [])
    gen_id = seeded["general_dept_id"]
    others = [d["id"] for d in depts if d["id"] != gen_id]
    if others:
        return others[0]
    # Fallback: same dept (test will verify 409 either way)
    return gen_id


@pytest_asyncio.fixture
async def patient_token(client: AsyncClient, seeded) -> str:
    """Log in as the demo patient and return the access token."""
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "patient@demo.carequeue.local", "password": os.environ["DEMO_PATIENT_PASSWORD"]},
    )
    assert resp.status_code == 200, f"Demo patient login failed: {resp.text}"
    return resp.json()["access_token"]
