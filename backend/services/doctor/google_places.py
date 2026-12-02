"""Google Places API (New) proxy service.

Calls are made server-side so the unrestricted API key is never exposed to browsers.
All results are normalized to a consistent CareQueuePlaceResult schema.

If GOOGLE_MAPS_API_KEY is not set, all functions return empty results with a warning
so the app continues to work without a Google Cloud project.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from shared.config import get_settings

logger = logging.getLogger("carequeue.google_places")

PLACES_NEW_BASE = "https://places.googleapis.com/v1"
NEARBY_SEARCH_URL = f"{PLACES_NEW_BASE}/places:searchNearby"
PLACE_DETAILS_URL = f"{PLACES_NEW_BASE}/places"

# Types to search for in the Google Places API (New)
HEALTHCARE_TYPES = ["hospital", "doctor", "pharmacy", "health"]

# Fields to request from the Places API
NEARBY_FIELD_MASK = (
    "places.id,places.displayName,places.formattedAddress,places.location,"
    "places.rating,places.userRatingCount,places.regularOpeningHours,"
    "places.internationalPhoneNumber,places.websiteUri,places.types,"
    "places.businessStatus,places.googleMapsUri,places.shortFormattedAddress"
)

DETAILS_FIELD_MASK = (
    "id,displayName,formattedAddress,location,rating,userRatingCount,"
    "regularOpeningHours,internationalPhoneNumber,websiteUri,types,"
    "businessStatus,googleMapsUri,shortFormattedAddress,addressComponents"
)


def _api_key() -> str:
    return get_settings().google_maps_api_key


def _has_api_key() -> bool:
    key = _api_key()
    return bool(key and key.strip() and not key.startswith("YOUR_"))


def _extract_locality(address_components: list[dict]) -> str | None:
    """Extract locality/sublocality from address components."""
    for comp in address_components:
        types = comp.get("types", [])
        if "sublocality_level_1" in types or "sublocality" in types:
            return comp.get("longText")
    for comp in address_components:
        types = comp.get("types", [])
        if "locality" in types:
            return comp.get("longText")
    return None


def _normalize_place(place: dict, user_lat: float | None = None, user_lon: float | None = None) -> dict:
    """Normalize a Google Places API (New) place response to CareQueue format."""
    loc = place.get("location", {})
    lat = loc.get("latitude")
    lon = loc.get("longitude")

    distance_km: float | None = None
    if user_lat is not None and user_lon is not None and lat is not None and lon is not None:
        from services.doctor.etl import haversine_km
        distance_km = round(haversine_km(user_lat, user_lon, lat, lon), 2)

    display_name = place.get("displayName", {})
    name = display_name.get("text", "") if isinstance(display_name, dict) else str(display_name)

    opening_hours = place.get("regularOpeningHours", {})
    is_open_now = opening_hours.get("openNow") if opening_hours else None

    # Determine locality from address components (not always present in nearby search)
    address_components = place.get("addressComponents", [])
    locality = _extract_locality(address_components) if address_components else None

    return {
        "place_id": place.get("id"),
        "name": name,
        "formatted_address": place.get("formattedAddress") or place.get("shortFormattedAddress"),
        "locality": locality,
        "latitude": lat,
        "longitude": lon,
        "types": place.get("types", []),
        "rating": place.get("rating"),
        "user_ratings_total": place.get("userRatingCount"),
        "is_open_now": is_open_now,
        "phone": place.get("internationalPhoneNumber"),
        "website": place.get("websiteUri"),
        "google_maps_url": place.get("googleMapsUri"),
        "distance_km": distance_km,
        "distance_label": f"≈ {distance_km:.1f} km away" if distance_km is not None else None,
        "business_status": place.get("businessStatus", "OPERATIONAL"),
        # CareQueue-specific: will be populated by the router when matched
        "carequeue_hospital_id": None,
        "carequeue_onboarding_state": None,
        "live_queue_enabled": False,
        "source": "google_places",
    }


async def search_nearby_places(
    lat: float,
    lon: float,
    radius_m: float = 5000.0,
    place_types: list[str] | None = None,
) -> list[dict]:
    """Call Google Places API Nearby Search (New) and return normalized results.

    Returns an empty list if the API key is not configured, so the application
    degrades gracefully to the existing DB-backed discovery.
    """
    if not _has_api_key():
        logger.warning("GOOGLE_MAPS_API_KEY not configured – Google Places nearby search skipped.")
        return []

    types = place_types or ["hospital", "doctor"]
    request_body: dict[str, Any] = {
        "locationRestriction": {
            "circle": {
                "center": {"latitude": lat, "longitude": lon},
                "radius": radius_m,
            }
        },
        "includedTypes": types,
        "maxResultCount": 20,
        "rankPreference": "DISTANCE",
    }

    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": _api_key(),
        "X-Goog-FieldMask": NEARBY_FIELD_MASK,
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(NEARBY_SEARCH_URL, json=request_body, headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 403:
            logger.error("Google Places API: 403 Forbidden – check API key and Places API (New) is enabled in Google Cloud Console.")
        elif status == 429:
            logger.warning("Google Places API: 429 rate limit exceeded.")
        else:
            logger.error("Google Places API HTTP error %s: %s", status, exc.response.text[:200])
        return []
    except httpx.RequestError as exc:
        logger.error("Google Places API network error: %s", exc)
        return []

    places = data.get("places", [])
    return [_normalize_place(p, user_lat=lat, user_lon=lon) for p in places]


async def get_place_details(place_id: str) -> dict | None:
    """Fetch detailed information for a single Google Place.

    Returns None if the API key is not configured or if the request fails.
    """
    if not _has_api_key():
        logger.warning("GOOGLE_MAPS_API_KEY not configured – Google Places details skipped.")
        return None

    url = f"{PLACE_DETAILS_URL}/{place_id}"
    headers = {
        "X-Goog-Api-Key": _api_key(),
        "X-Goog-FieldMask": DETAILS_FIELD_MASK,
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPStatusError as exc:
        logger.error("Google Places details HTTP error %s for place %s", exc.response.status_code, place_id)
        return None
    except httpx.RequestError as exc:
        logger.error("Google Places details network error for place %s: %s", place_id, exc)
        return None

    return _normalize_place(data)
