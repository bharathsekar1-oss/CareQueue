from __future__ import annotations

import asyncio
import os

import pytest

from shared.demo_seed import seed_demo_environment


@pytest.mark.asyncio
async def test_verified_hospitals_filters_and_search(client):
    await seed_demo_environment()

    resp = await client.get("/api/v1/hospitals/nearby")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] >= 22

    names = [h["name"] for h in data["hospitals"]]
    assert len(set(names)) == data["count"]
    assert "Apollo Hospitals, Greams Road" in names
    assert "Fortis Malar Hospital, Adyar" in names

    apollo = next(h for h in data["hospitals"] if h["name"] == "Apollo Hospitals, Greams Road")
    assert apollo["verification_status"] == "verified"
    assert apollo["data_source"] == "official_public_directory"
    assert apollo["is_demo"] is True
    assert apollo["queue_is_simulated"] is True
    assert apollo["pincode"] == "600006"

    # Locality filter
    adyar = await client.get("/api/v1/hospitals/nearby", params={"locality": "Adyar"})
    assert adyar.status_code == 200
    assert any(h["name"] == "Fortis Malar Hospital, Adyar" for h in adyar.json()["hospitals"])

    # Type filter
    clinics = await client.get("/api/v1/hospitals/nearby", params={"type": "clinic"})
    assert clinics.status_code == 200
    assert all(h["facility_type"] == "clinic" for h in clinics.json()["hospitals"])

    # Search filter
    search = await client.get("/api/v1/hospitals/nearby", params={"q": "Kilpauk"})
    assert search.status_code == 200
    assert any("Kilpauk" in h["name"] for h in search.json()["hospitals"])


@pytest.mark.asyncio
async def test_queue_details_booking_duplicate_prevention_and_lifecycle(client):
    os.environ["DEMO_MODE"] = "true"
    from shared.config import get_settings

    get_settings.cache_clear()

    seeded = await seed_demo_environment()
    hospital_id = seeded["hospital_id"]
    dept_id = seeded["general_dept_id"]

    # Fetch hospital detail & department queues
    detail = await client.get(f"/api/v1/hospitals/{hospital_id}")
    assert detail.status_code == 200
    d_json = detail.json()
    assert d_json["verification_status"] == "verified"
    assert len(d_json["departments"]) >= 3
    gen_dept = next(d for d in d_json["departments"] if d["id"] == dept_id)
    assert gen_dept["current_token_number"] is not None
    assert gen_dept["avg_consultation_minutes"] > 0
    assert gen_dept["queue_status"] in {"OPEN", "BUSY"}
    assert gen_dept["last_updated_at"] is not None
    assert gen_dept["is_simulated"] is True
    assert len(d_json["doctors"]) >= 1

    # Unauthenticated booking must fail with 401
    unauth = await client.post("/api/v1/queues/tokens", json={"hospital_id": hospital_id, "department_id": dept_id})
    assert unauth.status_code == 401

    # Login as seeded demo patient
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "patient@demo.carequeue.local", "password": os.environ["DEMO_PATIENT_PASSWORD"]},
    )
    assert login.status_code == 200
    p_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Book ahead (BOOKED status) with doctor selection
    doc_id = d_json["doctors"][0]["id"]
    booked = await client.post(
        "/api/v1/queues/tokens",
        json={"hospital_id": hospital_id, "department_id": dept_id, "doctor_id": doc_id, "book_only": True},
        headers=p_headers,
    )
    assert booked.status_code == 201
    b_json = booked.json()
    assert b_json["status"] == "BOOKED"
    assert b_json["doctor_id"] == doc_id
    assert b_json["hospital_name"] == "Apollo Hospitals, Greams Road"
    token_id = b_json["id"]

    # Duplicate booking in same department today must return 409 Conflict
    dup = await client.post(
        "/api/v1/queues/tokens",
        json={"hospital_id": hospital_id, "department_id": dept_id},
        headers=p_headers,
    )
    assert dup.status_code == 409

    # Check in transitions BOOKED -> WAITING
    checked = await client.post(f"/api/v1/queues/tokens/{token_id}/check-in", headers=p_headers)
    assert checked.status_code == 200
    assert checked.json()["status"] == "WAITING"

    # Patient dashboard visits includes full details
    visits = await client.get("/api/v1/patients/me/visits", headers=p_headers)
    assert visits.status_code == 200
    v_item = visits.json()["visits"][0]
    assert v_item["token_id"] == token_id
    assert v_item["hospital_address"] is not None
    assert v_item["doctor_name"] is not None
    assert v_item["can_cancel"] is True

    # Demo progression: WAITING -> CALLED -> IN_CONSULTATION -> COMPLETED
    for expected_status in ("CALLED", "IN_CONSULTATION", "COMPLETED"):
        adv = await client.post(f"/api/v1/queues/demo/advance/{token_id}", headers=p_headers)
        assert adv.status_code == 200
        assert adv.json()["status"] == expected_status

    # Cannot cancel COMPLETED token
    cancel_completed = await client.post(f"/api/v1/queues/tokens/{token_id}/cancel", headers=p_headers)
    assert cancel_completed.status_code == 409


@pytest.mark.asyncio
async def test_concurrent_token_bookings_generate_unique_sequences(client):
    seeded = await seed_demo_environment()
    hospital_id = seeded["hospital_id"]
    dept_id = seeded["general_dept_id"]

    headers_list = []
    for i in range(5):
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": f"concurrent_{i}@example.com",
                "password": "Password#1",
                "full_name": f"Concurrent Patient {i}",
                "consent_accepted": True,
            },
        )
        assert reg.status_code == 201
        headers_list.append({"Authorization": f"Bearer {reg.json()['access_token']}"})

    responses = await asyncio.gather(
        *[
            client.post(
                "/api/v1/queues/tokens",
                json={"hospital_id": hospital_id, "department_id": dept_id},
                headers=h,
            )
            for h in headers_list
        ]
    )
    assert all(r.status_code == 201 for r in responses)
    token_numbers = [r.json()["token_number"] for r in responses]
    assert len(set(token_numbers)) == 5
