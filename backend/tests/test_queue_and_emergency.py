from __future__ import annotations

import os

import pytest

from shared.demo_seed import seed_demo_environment


@pytest.mark.asyncio
async def test_full_queue_lifecycle_emergency_override_and_honesty(client):
    seeded = await seed_demo_environment()
    hospital_id = seeded["hospital_id"]
    dept_id = seeded["general_dept_id"]

    # Register two patients
    p1 = await client.post(
        "/api/v1/auth/register",
        json={"email": "p1@example.com", "password": "Password#1", "full_name": "Patient One", "consent_accepted": True},
    )
    p2 = await client.post(
        "/api/v1/auth/register",
        json={"email": "p2@example.com", "password": "Password#1", "full_name": "Patient Two", "consent_accepted": True},
    )
    p1_h = {"Authorization": f"Bearer {p1.json()['access_token']}"}
    p2_h = {"Authorization": f"Bearer {p2.json()['access_token']}"}

    # Both generate tokens sequentially
    t1 = await client.post("/api/v1/queues/tokens", json={"hospital_id": hospital_id, "department_id": dept_id}, headers=p1_h)
    t2 = await client.post("/api/v1/queues/tokens", json={"hospital_id": hospital_id, "department_id": dept_id}, headers=p2_h)
    assert t1.status_code == 201 and t2.status_code == 201
    assert t1.json()["token_number"] == "GEN-001"
    assert t2.json()["token_number"] == "GEN-002"
    assert t2.json()["patients_ahead"] == 1
    assert t2.json()["is_estimate"] is True

    # Patient CANNOT assign emergency priority
    forbidden = await client.post(
        f"/api/v1/queues/tokens/{t2.json()['id']}/emergency-override",
        json={"reason": "Self emergency attempt"},
        headers=p2_h,
    )
    assert forbidden.status_code == 403

    # Receptionist logs in and assigns emergency priority to t2 with mandatory reason
    rec_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "reception@demo.carequeue.local", "password": os.environ["DEMO_RECEPTIONIST_PASSWORD"]},
    )
    rec_h = {"Authorization": f"Bearer {rec_login.json()['access_token']}"}

    override = await client.post(
        f"/api/v1/queues/tokens/{t2.json()['id']}/emergency-override",
        json={"reason": "Acute chest discomfort reported at desk"},
        headers=rec_h,
    )
    assert override.status_code == 200
    assert override.json()["priority_level"] == "EMERGENCY"
    assert override.json()["queue_position"] == 1

    # Public display exposes zero PII (only token_number, status, department)
    pub = await client.get(f"/api/v1/queues/public/{hospital_id}")
    assert pub.status_code == 200
    raw_text = pub.text
    assert "Patient One" not in raw_text
    assert "Patient Two" not in raw_text
    assert "p1@example.com" not in raw_text

    # Doctor calls next -> should get GEN-002 (emergency) first!
    doc_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "doctor@demo.carequeue.local", "password": os.environ["DEMO_PRIMARY_DOCTOR_PASSWORD"]},
    )
    doc_h = {"Authorization": f"Bearer {doc_login.json()['access_token']}"}

    called = await client.post(f"/api/v1/queues/departments/{dept_id}/call-next", headers=doc_h)
    assert called.status_code == 200
    assert called.json()["token_number"] == "GEN-002"
    assert called.json()["status"] == "CALLED"

    started = await client.post(f"/api/v1/queues/tokens/{t2.json()['id']}/start", headers=doc_h)
    assert started.status_code == 200
    assert started.json()["status"] == "IN_CONSULTATION"

    completed = await client.post(f"/api/v1/queues/tokens/{t2.json()['id']}/complete", headers=doc_h)
    assert completed.status_code == 200
    assert completed.json()["status"] == "COMPLETED"

    # Patient 1 cancels remaining WAITING token
    cancelled = await client.post(f"/api/v1/queues/tokens/{t1.json()['id']}/cancel", headers=p1_h)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
