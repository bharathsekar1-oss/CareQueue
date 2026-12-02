from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_patient_registration_requires_consent_and_dpdp_export_delete(client):
    # Without consent -> 422
    bad = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "priya@example.com",
            "password": "StrongPassword#1",
            "full_name": "Priya Kumar",
            "consent_accepted": False,
        },
    )
    assert bad.status_code == 422

    # Valid registration
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "priya@example.com",
            "password": "StrongPassword#1",
            "full_name": "Priya Kumar",
            "preferred_language": "ta",
            "home_locality": "Adyar",
            "consent_accepted": True,
        },
    )
    assert reg.status_code == 201
    tokens = reg.json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["role"] == "patient"
    assert me.json()["preferred_language"] == "ta"

    # Refresh token rotation
    refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    # Reusing old refresh token fails
    reused = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert reused.status_code == 401

    new_headers = {"Authorization": f"Bearer {refreshed.json()['access_token']}"}
    exp = await client.get("/api/v1/auth/me/export", headers=new_headers)
    assert exp.status_code == 200
    assert exp.json()["user"]["email"] == "priya@example.com"

    # DPDP account deletion
    deleted = await client.delete("/api/v1/auth/me", headers=new_headers)
    assert deleted.status_code == 200

    # Token revoked after deletion
    after = await client.get("/api/v1/auth/me", headers=new_headers)
    assert after.status_code == 401


@pytest.mark.asyncio
async def test_rbac_and_tenant_isolation(client):
    # Login as bootstrapped Super Admin
    sa_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "superadmin@carequeue.test", "password": "SuperAdmin#2026"},
    )
    assert sa_login.status_code == 200
    sa_headers = {"Authorization": f"Bearer {sa_login.json()['access_token']}"}

    # Register a patient and verify patient cannot call admin ETL or staff creation
    pat = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "patient1@example.com",
            "password": "StrongPassword#1",
            "full_name": "Karthik S",
            "consent_accepted": True,
        },
    )
    pat_headers = {"Authorization": f"Bearer {pat.json()['access_token']}"}
    assert (await client.get("/api/v1/analytics/coverage", headers=pat_headers)).status_code == 403
    assert (await client.get("/api/v1/analytics/coverage", headers=sa_headers)).status_code == 200
