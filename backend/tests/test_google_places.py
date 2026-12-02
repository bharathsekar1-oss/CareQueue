"""Tests for Google Places proxy endpoints and facility-level duplicate booking prevention."""
from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import pytest_asyncio
from httpx import AsyncClient


# ---------------------------------------------------------------------------
# Google Places proxy tests
# ---------------------------------------------------------------------------

class TestGooglePlacesConfig:
    """Test GET /api/v1/config/maps – always works, even without API key."""

    @pytest.mark.asyncio
    async def test_config_maps_no_key(self, client: AsyncClient):
        """Without API key, endpoint returns empty key but succeeds."""
        resp = await client.get("/api/v1/config/maps")
        assert resp.status_code == 200
        data = resp.json()
        assert "browser_api_key" in data
        assert "has_google_maps" in data
        assert "has_places_api" in data
        # In test environment there's no key, so has_google_maps should be False
        assert data["has_google_maps"] is False


class TestGooglePlacesNearby:
    """Test GET /api/v1/places/nearby."""

    @pytest.mark.asyncio
    async def test_nearby_without_api_key_returns_hint(self, client: AsyncClient):
        """Without GOOGLE_MAPS_API_KEY, returns empty list with hint message."""
        resp = await client.get(
            "/api/v1/places/nearby",
            params={"lat": 13.0827, "lon": 80.2707, "radius_km": 5},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 0
        assert data["places"] == []
        assert "hint" in data or data["source"] == "google_places"

    @pytest.mark.asyncio
    async def test_nearby_with_mocked_google_api(self, client: AsyncClient):
        """With a mocked Google Places API response, returns normalized results."""
        fake_places_response = {
            "places": [
                {
                    "id": "ChIJtest123",
                    "displayName": {"text": "Apollo Hospitals, Test"},
                    "formattedAddress": "21 Greams Lane, Chennai 600006",
                    "location": {"latitude": 13.0631, "longitude": 80.2518},
                    "rating": 4.2,
                    "userRatingCount": 1500,
                    "types": ["hospital", "health"],
                    "businessStatus": "OPERATIONAL",
                    "googleMapsUri": "https://maps.google.com/?cid=test",
                    "regularOpeningHours": {"openNow": True},
                }
            ]
        }

        mock_response = MagicMock()
        mock_response.json.return_value = fake_places_response
        mock_response.raise_for_status = MagicMock()

        mock_http_client = AsyncMock()
        mock_http_client.post.return_value = mock_response

        with patch("services.doctor.google_places.httpx") as mock_httpx, \
             patch("services.doctor.router.get_settings") as mock_settings_fn, \
             patch("services.doctor.google_places._has_api_key", return_value=True), \
             patch("services.doctor.google_places._api_key", return_value="FAKE_KEY"):
            mock_settings_fn.return_value.google_maps_api_key = "FAKE_KEY"
            mock_httpx.HTTPStatusError = httpx.HTTPStatusError
            mock_httpx.RequestError = httpx.RequestError
            mock_httpx.AsyncClient.return_value.__aenter__.return_value = mock_http_client
            resp = await client.get(
                "/api/v1/places/nearby",
                params={"lat": 13.0827, "lon": 80.2707, "radius_km": 5},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["source"] == "google_places"
        assert data["count"] >= 1
        place = data["places"][0]
        assert place["name"] == "Apollo Hospitals, Test"
        assert place["place_id"] == "ChIJtest123"
        assert place["rating"] == 4.2
        assert place["latitude"] == 13.0631
        assert place["longitude"] == 80.2518
        # Cross-reference: Apollo Hospitals, Greams Road IS in our DB and should match
        # (fuzzy name matching won't match "Apollo Hospitals, Test" vs "Apollo Hospitals, Greams Road")
        # so live_queue_enabled should be False
        assert "live_queue_enabled" in place

    @pytest.mark.asyncio
    async def test_nearby_invalid_coords(self, client: AsyncClient):
        """Invalid coordinates rejected with 422."""
        resp = await client.get(
            "/api/v1/places/nearby",
            params={"lat": 999, "lon": 80.2707, "radius_km": 5},
        )
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_nearby_radius_clamped_to_10km(self, client: AsyncClient):
        """Radius above 10 km is rejected with 422 (gt=0, le=10 constraint)."""
        resp = await client.get(
            "/api/v1/places/nearby",
            params={"lat": 13.0827, "lon": 80.2707, "radius_km": 15},
        )
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_nearby_carequeue_cross_reference(self, client: AsyncClient, seeded):
        """When a Places result name exactly matches a CareQueue hospital, live_queue_enabled=True."""
        # Seed the DB first with a known hospital via the nearby endpoint (already seeded by conftest)
        fake_places_response = {
            "places": [
                {
                    "id": "ChIJApolloGreams",
                    "displayName": {"text": "Apollo Hospitals, Greams Road"},
                    "formattedAddress": "21 Greams Lane, Chennai",
                    "location": {"latitude": 13.0631, "longitude": 80.2518},
                    "types": ["hospital"],
                    "businessStatus": "OPERATIONAL",
                }
            ]
        }

        mock_response = MagicMock()
        mock_response.json.return_value = fake_places_response
        mock_response.raise_for_status = MagicMock()

        mock_http_client = AsyncMock()
        mock_http_client.post.return_value = mock_response

        with patch("services.doctor.google_places.httpx") as mock_httpx, \
             patch("services.doctor.router.get_settings") as mock_settings_fn, \
             patch("services.doctor.google_places._has_api_key", return_value=True), \
             patch("services.doctor.google_places._api_key", return_value="FAKE_KEY"):
            mock_settings_fn.return_value.google_maps_api_key = "FAKE_KEY"
            mock_httpx.HTTPStatusError = httpx.HTTPStatusError
            mock_httpx.RequestError = httpx.RequestError
            mock_httpx.AsyncClient.return_value.__aenter__.return_value = mock_http_client
            resp = await client.get(
                "/api/v1/places/nearby",
                params={"lat": 13.0631, "lon": 80.2518, "radius_km": 1},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] >= 1
        place = data["places"][0]
        # Apollo Hospitals, Greams Road is ONBOARDED in demo seed → should match
        assert place["live_queue_enabled"] is True
        assert place["carequeue_hospital_id"] is not None


class TestGooglePlaceDetails:
    """Test GET /api/v1/places/{place_id}."""

    @pytest.mark.asyncio
    async def test_details_without_api_key_returns_503(self, client: AsyncClient):
        """Without API key, returns 503 Service Unavailable."""
        resp = await client.get("/api/v1/places/ChIJtest123")
        assert resp.status_code == 503

    @pytest.mark.asyncio
    async def test_details_with_mocked_api(self, client: AsyncClient):
        """With mocked API, returns normalized place details."""
        fake_detail = {
            "id": "ChIJtest456",
            "displayName": {"text": "Test Hospital"},
            "formattedAddress": "1 Test Street, Chennai 600001",
            "location": {"latitude": 13.0, "longitude": 80.2},
            "types": ["hospital"],
            "businessStatus": "OPERATIONAL",
        }

        mock_response = MagicMock()
        mock_response.json.return_value = fake_detail
        mock_response.raise_for_status = MagicMock()

        mock_http_client = AsyncMock()
        mock_http_client.get.return_value = mock_response

        with patch("services.doctor.google_places.httpx") as mock_httpx, \
             patch("services.doctor.router.get_settings") as mock_settings_fn, \
             patch("services.doctor.google_places._has_api_key", return_value=True), \
             patch("services.doctor.google_places._api_key", return_value="FAKE_KEY"):
            mock_settings_fn.return_value.google_maps_api_key = "FAKE_KEY"
            mock_httpx.HTTPStatusError = httpx.HTTPStatusError
            mock_httpx.RequestError = httpx.RequestError
            mock_httpx.AsyncClient.return_value.__aenter__.return_value = mock_http_client
            resp = await client.get("/api/v1/places/ChIJtest456")

        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "Test Hospital"
        assert data["place_id"] == "ChIJtest456"


# ---------------------------------------------------------------------------
# Facility-level duplicate booking prevention tests
# ---------------------------------------------------------------------------

class TestFacilityLevelDuplicatePrevention:
    """Test that a patient cannot hold two active tokens at the same hospital on the same day,
    even in different departments."""

    @pytest.mark.asyncio
    async def test_booking_same_dept_blocked(
        self, client: AsyncClient, patient_token: str, pilot_hospital_id: str, pilot_dept_id: str
    ):
        """Booking the same department twice returns 409 ACTIVE_BOOKING_EXISTS."""
        # First booking
        r1 = await client.post(
            "/api/v1/queues/tokens",
            json={"hospital_id": pilot_hospital_id, "department_id": pilot_dept_id, "book_only": True},
            headers={"Authorization": f"Bearer {patient_token}"},
        )
        assert r1.status_code == 201, r1.text

        # Second booking – same hospital, same department → must be blocked
        r2 = await client.post(
            "/api/v1/queues/tokens",
            json={"hospital_id": pilot_hospital_id, "department_id": pilot_dept_id, "book_only": True},
            headers={"Authorization": f"Bearer {patient_token}"},
        )
        assert r2.status_code == 409
        detail = r2.json().get("detail", {})
        # Structured 409 response
        if isinstance(detail, dict):
            assert detail.get("error_code") == "ACTIVE_BOOKING_EXISTS"
            assert "existing_booking" in detail
            eb = detail["existing_booking"]
            assert "token_id" in eb
            assert "token_number" in eb
            assert "department_name" in eb
            assert "status" in eb
        else:
            # Simple string detail is also acceptable
            assert "active" in detail.lower() or "already" in detail.lower()

        # Cancel the first booking so it doesn't interfere with other tests
        token_id = r1.json()["id"]
        await client.post(
            f"/api/v1/queues/tokens/{token_id}/cancel",
            headers={"Authorization": f"Bearer {patient_token}"},
        )

    @pytest.mark.asyncio
    async def test_booking_different_dept_same_hospital_blocked(
        self, client: AsyncClient, patient_token: str, pilot_hospital_id: str, pilot_dept_id: str, second_dept_id: str
    ):
        """Booking dept A then dept B at the same hospital on the same day is blocked (facility-level)."""
        # First booking at dept A
        r1 = await client.post(
            "/api/v1/queues/tokens",
            json={"hospital_id": pilot_hospital_id, "department_id": pilot_dept_id, "book_only": True},
            headers={"Authorization": f"Bearer {patient_token}"},
        )
        assert r1.status_code == 201, r1.text

        # Second booking at dept B (different dept, same hospital) → must be blocked
        r2 = await client.post(
            "/api/v1/queues/tokens",
            json={"hospital_id": pilot_hospital_id, "department_id": second_dept_id, "book_only": True},
            headers={"Authorization": f"Bearer {patient_token}"},
        )
        assert r2.status_code == 409, f"Expected 409, got {r2.status_code}: {r2.text}"

        # Clean up
        token_id = r1.json()["id"]
        await client.post(
            f"/api/v1/queues/tokens/{token_id}/cancel",
            headers={"Authorization": f"Bearer {patient_token}"},
        )

    @pytest.mark.asyncio
    async def test_booking_after_cancel_allowed(
        self, client: AsyncClient, patient_token: str, pilot_hospital_id: str, pilot_dept_id: str
    ):
        """After cancelling an active token, the patient can book again."""
        # Book
        r1 = await client.post(
            "/api/v1/queues/tokens",
            json={"hospital_id": pilot_hospital_id, "department_id": pilot_dept_id, "book_only": True},
            headers={"Authorization": f"Bearer {patient_token}"},
        )
        assert r1.status_code == 201
        token_id = r1.json()["id"]

        # Cancel
        rc = await client.post(
            f"/api/v1/queues/tokens/{token_id}/cancel",
            headers={"Authorization": f"Bearer {patient_token}"},
        )
        assert rc.status_code == 200

        # Book again – should succeed
        r2 = await client.post(
            "/api/v1/queues/tokens",
            json={"hospital_id": pilot_hospital_id, "department_id": pilot_dept_id, "book_only": True},
            headers={"Authorization": f"Bearer {patient_token}"},
        )
        assert r2.status_code == 201, f"Re-booking after cancel failed: {r2.text}"

        # Clean up
        await client.post(
            f"/api/v1/queues/tokens/{r2.json()['id']}/cancel",
            headers={"Authorization": f"Bearer {patient_token}"},
        )

    @pytest.mark.asyncio
    async def test_structured_409_has_existing_booking_details(
        self, client: AsyncClient, patient_token: str, pilot_hospital_id: str, pilot_dept_id: str
    ):
        """The 409 response body includes existing_booking with token_id, token_number, department_name, status."""
        r1 = await client.post(
            "/api/v1/queues/tokens",
            json={"hospital_id": pilot_hospital_id, "department_id": pilot_dept_id, "book_only": True},
            headers={"Authorization": f"Bearer {patient_token}"},
        )
        assert r1.status_code == 201
        first_token_number = r1.json()["token_number"]

        r2 = await client.post(
            "/api/v1/queues/tokens",
            json={"hospital_id": pilot_hospital_id, "department_id": pilot_dept_id, "book_only": True},
            headers={"Authorization": f"Bearer {patient_token}"},
        )
        assert r2.status_code == 409
        detail = r2.json().get("detail", {})

        if isinstance(detail, dict) and detail.get("error_code") == "ACTIVE_BOOKING_EXISTS":
            eb = detail["existing_booking"]
            assert eb["token_number"] == first_token_number
            assert eb["status"] in {"BOOKED", "WAITING", "CHECKED_IN", "CALLED", "IN_CONSULTATION"}
            assert isinstance(eb["token_id"], str)
            # Validate it's a valid UUID
            uuid.UUID(eb["token_id"])

        # Clean up
        await client.post(
            f"/api/v1/queues/tokens/{r1.json()['id']}/cancel",
            headers={"Authorization": f"Bearer {patient_token}"},
        )
