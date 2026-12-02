from __future__ import annotations

import json
import math
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.config import get_settings, load_region_config
from shared.external_clients import fetch_overpass
from shared.models import EtlRun, FacilityType, Hospital, OnboardingState

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_NORM_NAME_RE = re.compile(r"[^a-z0-9]")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def normalize_name(name: str) -> str:
    cleaned = _NORM_NAME_RE.sub("", name.lower())
    for suffix in ("hospital", "hospitals", "clinic", "clinics", "medicalcentre", "medicalcenter"):
        cleaned = cleaned.replace(suffix, "")
    return cleaned or name.lower()


def build_overpass_query(region_cfg: dict[str, Any], mode: str = "bbox") -> str:
    timeout = int(region_cfg.get("etl", {}).get("overpass_timeout_seconds", 120))
    if mode == "admin_area":
        area_name = region_cfg.get("admin_area_name", "Greater Chennai Corporation")
        return f"""
[out:json][timeout:{timeout}];
area["name"="{area_name}"]->.searchArea;
(
  nwr["amenity"="hospital"](area.searchArea);
  nwr["healthcare"="hospital"](area.searchArea);
  nwr["amenity"="clinic"](area.searchArea);
  nwr["healthcare"="clinic"](area.searchArea);
);
out center tags;
""".strip()

    bbox = region_cfg["bbox"]
    s, w, n, e = bbox["south"], bbox["west"], bbox["north"], bbox["east"]
    return f"""
[out:json][timeout:{timeout}];
(
  nwr["amenity"="hospital"]({s},{w},{n},{e});
  nwr["healthcare"="hospital"]({s},{w},{n},{e});
  nwr["amenity"="clinic"]({s},{w},{n},{e});
  nwr["healthcare"="clinic"]({s},{w},{n},{e});
);
out center tags;
""".strip()


def _extract_coords(elem: dict[str, Any]) -> tuple[float | None, float | None]:
    if "lat" in elem and "lon" in elem:
        return float(elem["lat"]), float(elem["lon"])
    center = elem.get("center") or {}
    if "lat" in center and "lon" in center:
        return float(center["lat"]), float(center["lon"])
    return None, None


def _compose_address(tags: dict[str, str]) -> str | None:
    if tags.get("addr:full"):
        return tags["addr:full"]
    parts = [
        tags.get("addr:housenumber"),
        tags.get("addr:street"),
        tags.get("addr:suburb") or tags.get("addr:neighbourhood") or tags.get("addr:place"),
        tags.get("addr:city"),
        tags.get("addr:postcode"),
    ]
    joined = ", ".join(p.strip() for p in parts if p and p.strip())
    return joined or None


def normalize_overpass_element(elem: dict[str, Any], region_id: str) -> dict[str, Any] | None:
    tags: dict[str, str] = elem.get("tags") or {}
    lat, lon = _extract_coords(elem)
    if lat is None or lon is None:
        return None

    amenity = tags.get("amenity", "")
    healthcare = tags.get("healthcare", "")
    if amenity == "hospital" or healthcare == "hospital":
        facility_type = FacilityType.HOSPITAL.value
    elif amenity == "clinic" or healthcare == "clinic":
        facility_type = FacilityType.CLINIC.value
    else:
        return None

    raw_name = (tags.get("name") or tags.get("name:en") or "").strip()
    needs_review = False
    if not raw_name:
        raw_name = f"Unnamed {facility_type} (OSM {elem.get('type')}/{elem.get('id')})"
        needs_review = True

    locality = (
        tags.get("addr:suburb")
        or tags.get("addr:neighbourhood")
        or tags.get("addr:place")
        or tags.get("addr:city")
    )
    phone = tags.get("phone") or tags.get("contact:phone")
    website = tags.get("website") or tags.get("contact:website")
    specialties_raw = tags.get("healthcare:speciality", "")
    specialties = [s.strip() for s in specialties_raw.split(";") if s.strip()] if specialties_raw else []
    slug_base = _SLUG_RE.sub("-", raw_name.lower()).strip("-")[:180] or "facility"
    osm_type = str(elem.get("type", "node"))
    osm_id = int(elem["id"])

    return {
        "osm_type": osm_type,
        "osm_id": osm_id,
        "name": raw_name[:255],
        "name_ta": tags.get("name:ta"),
        "slug": f"{slug_base}-{osm_type}-{osm_id}",
        "region_id": region_id,
        "facility_type": facility_type,
        "latitude": lat,
        "longitude": lon,
        "address_text": _compose_address(tags),
        "locality": locality[:120] if locality else None,
        "pincode": (tags.get("addr:postcode") or "")[:20] or None,
        "phone": phone[:64] if phone else None,
        "website": website[:512] if website else None,
        "opening_hours_raw": (tags.get("opening_hours") or "")[:255] or None,
        "emergency_tag": (tags.get("emergency") or "")[:32] or None,
        "operator_name": (tags.get("operator") or "")[:255] or None,
        "operator_type": (tags.get("operator:type") or "")[:64] or None,
        "specialties": specialties,
        "raw_tags": tags,
        "needs_review": needs_review,
    }


async def ingest_overpass_payload(
    db: AsyncSession,
    payload: dict[str, Any],
    *,
    region_id: str,
    snapshot_dir: Path | None = None,
) -> dict[str, Any]:
    """Idempotently upserts Overpass elements into PostgreSQL without overwriting ONBOARDED state."""
    now = datetime.now(timezone.utc)
    elements = payload.get("elements") or []
    seen_keys: set[tuple[str, int]] = set()
    inserted = 0
    updated = 0
    unnamed_for_review = 0
    probable_duplicates = 0

    snapshot_ref = None
    if snapshot_dir is not None:
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        snap_file = snapshot_dir / f"overpass_{region_id}_{now.strftime('%Y%m%dT%H%M%SZ')}.json"
        snap_file.write_text(json.dumps(payload), encoding="utf-8")
        snapshot_ref = str(snap_file)

    existing_rows = (
        await db.execute(select(Hospital).where(Hospital.region_id == region_id, Hospital.osm_id.is_not(None)))
    ).scalars().all()
    by_osm = {(h.osm_type, h.osm_id): h for h in existing_rows}

    for elem in elements:
        norm = normalize_overpass_element(elem, region_id)
        if norm is None:
            continue
        key = (norm["osm_type"], norm["osm_id"])
        seen_keys.add(key)
        if norm["needs_review"]:
            unnamed_for_review += 1

        existing = by_osm.get(key)
        point_wkt = f"SRID=4326;POINT({norm['longitude']} {norm['latitude']})"
        is_pg = db.bind is not None and db.bind.dialect.name == "postgresql"

        if existing is None:
            hospital = Hospital(
                id=uuid.uuid4(),
                onboarding_state=OnboardingState.DISCOVERED.value,
                last_synced_at=now,
                consecutive_misses=0,
                source_missing_at=None,
                location=point_wkt if is_pg else f"{norm['latitude']},{norm['longitude']}",
                **norm,
            )
            db.add(hospital)
            by_osm[key] = hospital
            inserted += 1
        else:
            for field in (
                "name",
                "name_ta",
                "facility_type",
                "latitude",
                "longitude",
                "address_text",
                "locality",
                "pincode",
                "phone",
                "website",
                "opening_hours_raw",
                "emergency_tag",
                "operator_name",
                "operator_type",
                "specialties",
                "raw_tags",
            ):
                setattr(existing, field, norm[field])
            existing.location = point_wkt if is_pg else f"{norm['latitude']},{norm['longitude']}"
            existing.source_missing_at = None
            existing.consecutive_misses = 0
            existing.last_synced_at = now
            if norm["needs_review"]:
                existing.needs_review = True
            updated += 1

    # Mark missing OSM items without deleting onboarded or existing records
    missing_marked = 0
    for key, hospital in by_osm.items():
        if key not in seen_keys:
            hospital.consecutive_misses += 1
            if hospital.source_missing_at is None:
                hospital.source_missing_at = now
            missing_marked += 1

    # Flag probable duplicates (same normalized name within 150 m)
    all_hospitals = list(by_osm.values())
    norm_index: dict[str, list[Hospital]] = {}
    for h in all_hospitals:
        if h.needs_review or h.duplicate_of_id is not None:
            continue
        norm_index.setdefault(normalize_name(h.name), []).append(h)

    for group in norm_index.values():
        if len(group) < 2:
            continue
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                if a.latitude is not None and b.latitude is not None:
                    if haversine_km(a.latitude, a.longitude, b.latitude, b.longitude) <= 0.15:
                        b.needs_review = True
                        probable_duplicates += 1

    await db.flush()
    return {
        "elements_received": len(elements),
        "inserted": inserted,
        "updated": updated,
        "missing_marked": missing_marked,
        "unnamed_for_review": unnamed_for_review,
        "probable_duplicates": probable_duplicates,
        "snapshot_ref": snapshot_ref,
    }


async def run_chennai_etl(
    db: AsyncSession,
    *,
    mode: str = "bbox",
    snapshot_dir: Path | None = None,
) -> EtlRun:
    region_cfg = load_region_config()
    region_id = region_cfg.get("region_id", get_settings().default_region_id)
    etl_run = EtlRun(source="overpass", region_id=region_id, status="RUNNING", counts={})
    db.add(etl_run)
    await db.commit()

    try:
        query = build_overpass_query(region_cfg, mode=mode)
        payload = await fetch_overpass(query)
        counts = await ingest_overpass_payload(db, payload, region_id=region_id, snapshot_dir=snapshot_dir)
        etl_run.status = "SUCCESS"
        etl_run.finished_at = datetime.now(timezone.utc)
        etl_run.snapshot_ref = counts.pop("snapshot_ref", None)
        etl_run.counts = counts
        await db.commit()
        return etl_run
    except Exception as exc:
        await db.rollback()
        etl_run = (await db.execute(select(EtlRun).where(EtlRun.id == etl_run.id))).scalar_one()
        etl_run.status = "FAILED"
        etl_run.finished_at = datetime.now(timezone.utc)
        etl_run.error = str(exc)[:1000]
        await db.commit()
        raise
