from __future__ import annotations

import logging
from pathlib import Path

import pytest

from services.doctor.etl import ingest_overpass_payload
from shared.database import get_session_factory
from shared.logging_utils import JsonPrivacyFormatter

SAMPLE_OVERPASS = {
    "elements": [
        {
            "type": "node",
            "id": 1001,
            "lat": 13.0067,
            "lon": 80.2206,
            "tags": {
                "amenity": "hospital",
                "name": "Guindy General Hospital",
                "name:ta": "கிண்டி பொது மருத்துவமனை",
                "addr:suburb": "Guindy",
                "addr:postcode": "600032",
                "phone": "+91 44 2235 1234",
                "operator:type": "government",
                "emergency": "yes",
            },
        },
        {
            "type": "way",
            "id": 2002,
            "center": {"lat": 13.0850, "lon": 80.2101},
            "tags": {
                "healthcare": "clinic",
                "name": "Anna Nagar Care Clinic",
                "addr:suburb": "Anna Nagar",
                "addr:postcode": "600040",
                "operator:type": "private",
            },
        },
        {
            "type": "node",
            "id": 3003,
            "lat": 13.0400,
            "lon": 80.2300,
            "tags": {"amenity": "clinic"},  # Unnamed -> needs_review
        },
    ]
}


@pytest.mark.asyncio
async def test_overpass_etl_idempotency_nearby_honesty_and_privacy(client, tmp_path: Path, caplog):
    async with get_session_factory()() as db:
        first = await ingest_overpass_payload(db, SAMPLE_OVERPASS, region_id="chennai", snapshot_dir=tmp_path)
        await db.commit()
        assert first["inserted"] == 3
        assert first["unnamed_for_review"] == 1

        # Re-run with same payload must update idempotently, never duplicate
        second = await ingest_overpass_payload(db, SAMPLE_OVERPASS, region_id="chennai", snapshot_dir=tmp_path)
        await db.commit()
        assert second["inserted"] == 0
        assert second["updated"] == 3

    # Nearby query inside Chennai (Guindy coordinates)
    with caplog.at_level(logging.INFO):
        nearby = await client.get("/api/v1/hospitals/nearby?lat=13.0067&lon=80.2206&radius_km=5")
    assert nearby.status_code == 200
    data = nearby.json()
    assert data["attribution"] == "© OpenStreetMap contributors"
    assert data["count"] == 1  # Unnamed excluded from public list; Anna Nagar > 5km away
    hosp = data["hospitals"][0]
    assert hosp["onboarding_state"] == "DISCOVERED"
    assert hosp["live_queue_enabled"] is False
    assert hosp["status_message"] == "Live queue not available at this hospital yet"
    assert "estimated_wait" not in hosp

    # Privacy check: coordinates scrubbed from logs
    formatter = JsonPrivacyFormatter("test")
    for rec in caplog.records:
        formatted = formatter.format(rec)
        assert "13.0067" not in formatted
        assert "80.2206" not in formatted

    # Outside Chennai -> empty with helpful hint
    outside = await client.get("/api/v1/hospitals/nearby?lat=28.6139&lon=77.2090&radius_km=10")
    assert outside.status_code == 200
    assert outside.json()["count"] == 0
    assert outside.json()["empty_hint"] is not None

    # Radius > 25 km rejected by validation
    too_wide = await client.get("/api/v1/hospitals/nearby?lat=13.08&lon=80.27&radius_km=100")
    assert too_wide.status_code == 422

    # Honesty guard: DISCOVERED hospital rejects token generation
    pat = await client.post(
        "/api/v1/auth/register",
        json={"email": "chennai_pat@example.com", "password": "Password#1", "full_name": "Arun V", "consent_accepted": True},
    )
    pat_h = {"Authorization": f"Bearer {pat.json()['access_token']}"}
    tok_attempt = await client.post(
        "/api/v1/queues/tokens",
        json={"hospital_id": hosp["id"], "department_id": hosp["id"]},
        headers=pat_h,
    )
    assert tok_attempt.status_code == 403

    # Join request on DISCOVERED hospital works
    jr = await client.post(
        f"/api/v1/hospitals/{hosp['id']}/join-request",
        json={"note": "Please join CareQueue"},
        headers=pat_h,
    )
    assert jr.status_code == 201


@pytest.mark.asyncio
async def test_chennai_demo_seed_filters_and_simulation(client):
    from shared.demo_seed import seed_demo_environment

    first = await seed_demo_environment()
    assert first["total_demo_facilities"] >= 20
    # Second run must be idempotent (0 newly created)
    second = await seed_demo_environment()
    assert second["newly_created"] == 0

    # Unfiltered nearby returns demo facilities across Chennai
    all_resp = await client.get("/api/v1/hospitals/nearby?radius_km=25&limit=50")
    assert all_resp.status_code == 200
    all_data = all_resp.json()
    assert all_data["count"] >= 20

    # Check simulated queue metrics on ONBOARDED demo hospital vs None on DISCOVERED
    onboarded_cards = [h for h in all_data["hospitals"] if h["live_queue_enabled"]]
    discovered_cards = [h for h in all_data["hospitals"] if not h["live_queue_enabled"]]
    assert len(onboarded_cards) >= 15
    assert len(discovered_cards) >= 3
    assert onboarded_cards[0]["is_demo"] is True
    assert onboarded_cards[0]["current_queue_length"] >= 1
    assert onboarded_cards[0]["estimated_wait_minutes"] >= 5
    assert discovered_cards[0]["current_queue_length"] is None
    assert discovered_cards[0]["estimated_wait_minutes"] is None

    # Filter by locality
    vel = await client.get("/api/v1/hospitals/nearby?locality=Velachery")
    assert vel.status_code == 200
    assert vel.json()["count"] >= 2
    assert all("Velachery" in (h["locality"] or "") for h in vel.json()["hospitals"])

    # Filter by type=clinic and onboarded=true
    clinics = await client.get("/api/v1/hospitals/nearby?type=clinic&onboarded=true")
    assert clinics.status_code == 200
    assert clinics.json()["count"] >= 5
    assert all(h["facility_type"] == "clinic" and h["live_queue_enabled"] for h in clinics.json()["hospitals"])

    # Search by q (address / locality / pincode)
    omr = await client.get("/api/v1/hospitals/nearby?q=OMR")
    assert omr.status_code == 200
    assert omr.json()["count"] >= 2

    # Localities endpoint lists target Chennai areas
    locs = await client.get("/api/v1/hospitals/localities")
    assert locs.status_code == 200
    loc_list = locs.json()["localities"]
    for expected in ("Velachery", "Tambaram", "Guindy", "Adyar", "Anna Nagar", "T. Nagar", "Porur", "Chromepet", "Sholinganallur", "OMR"):
        assert expected in loc_list


@pytest.mark.asyncio
async def test_demo_seed_requires_all_password_env_vars(test_app, monkeypatch):
    from shared.demo_seed import REQUIRED_DEMO_PASSWORD_ENV_VARS, seed_demo_environment

    monkeypatch.delenv("DEMO_PATIENT_PASSWORD", raising=False)
    monkeypatch.setenv("DEMO_RECEPTIONIST_PASSWORD", "   ")

    with pytest.raises(RuntimeError) as exc_info:
        await seed_demo_environment()

    msg = str(exc_info.value)
    assert "DEMO_PATIENT_PASSWORD" in msg
    assert "DEMO_RECEPTIONIST_PASSWORD" in msg
    for var_name in REQUIRED_DEMO_PASSWORD_ENV_VARS:
        if var_name not in ("DEMO_PATIENT_PASSWORD", "DEMO_RECEPTIONIST_PASSWORD"):
            assert var_name not in msg
            # Ensure actual configured secret values are never echoed in error message
            import os
            assert os.environ[var_name] not in msg
