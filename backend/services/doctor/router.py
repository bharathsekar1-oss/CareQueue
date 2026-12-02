from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from services.doctor.etl import haversine_km, run_chennai_etl
from services.doctor.google_places import get_place_details, search_nearby_places
from services.prediction.estimator import PredictionInput, get_estimator
from shared.cache import cache_aside, cache_invalidate_prefix
from shared.config import get_settings, load_region_config
from shared.database import get_db
from shared.demo_simulator import (
    get_simulated_department_metrics,
    get_simulated_queue_metrics,
    is_demo_simulation_enabled,
)
from shared.external_clients import fetch_osrm_eta_minutes, geocode_nominatim
from shared.models import (
    AuditLog,
    Department,
    Doctor,
    DoctorAvailabilityStatus,
    DoctorDepartment,
    EtlRun,
    Hospital,
    HospitalJoinRequest,
    OnboardingState,
    QueueToken,
    RoleName,
    TokenStatus,
    User,
)
from shared.rate_limiter import RateLimitDependency, client_ip_from_request
from shared.redis_client import get_redis
from shared.security import AuthContext, enforce_hospital_tenant, get_current_user, get_optional_user, hash_ip, require_roles

router = APIRouter(tags=["hospitals-doctors"])


class DepartmentCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    name_ta: str | None = Field(default=None, max_length=160)
    code: str = Field(min_length=2, max_length=16)
    avg_consultation_minutes: float = Field(default=12.0, gt=2.0, le=90.0)
    max_concurrent_doctors: int = Field(default=2, ge=1, le=20)
    operating_hours: dict | None = None


class JoinRequestCreate(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class ClaimHospitalRequest(BaseModel):
    contact_email: str = Field(min_length=5, max_length=255)
    representative_name: str = Field(min_length=2, max_length=160)
    notes: str | None = Field(default=None, max_length=500)


class DoctorAvailabilityUpdate(BaseModel):
    availability_status: str = Field(pattern="^(AVAILABLE|IN_CONSULTATION|ON_BREAK|UNAVAILABLE)$")
    status_reason: str | None = Field(default=None, max_length=255)


class PolicyUpdateRequest(BaseModel):
    allow_patient_cancel: bool | None = None
    max_daily_tokens_per_dept: int | None = Field(default=None, ge=10, le=2000)
    public_display_enabled: bool | None = None


def _serialize_hospital_card(
    h: Hospital,
    distance_km: float | None = None,
    *,
    queue_metrics: dict | None = None,
    departments_count: int = 0,
    doctors_count: int = 0,
) -> dict:
    is_onboarded = h.onboarding_state == OnboardingState.ONBOARDED.value
    is_demo = bool(getattr(h, "is_demo", False) or (h.raw_tags or {}).get("is_demo", False))
    data_source = getattr(h, "data_source", None) or (h.raw_tags or {}).get("data_source", "overpass")
    verification_status = getattr(h, "verification_status", None) or (h.raw_tags or {}).get("verification_status", "unverified")
    metrics = queue_metrics if is_onboarded else None
    queue_is_simulated = bool(metrics.get("is_simulated", False)) if metrics else (is_demo and is_demo_simulation_enabled())
    return {
        "id": str(h.id),
        "name": h.name,
        "name_ta": h.name_ta,
        "slug": h.slug,
        "facility_type": h.facility_type,
        "onboarding_state": h.onboarding_state,
        "live_queue_enabled": is_onboarded,
        "status_message": None if is_onboarded else "Live queue not available at this hospital yet",
        "latitude": h.latitude,
        "longitude": h.longitude,
        "distance_km": round(distance_km, 2) if distance_km is not None else None,
        "distance_label": f"≈ {distance_km:.1f} km away (straight line)" if distance_km is not None else None,
        "address_text": h.address_text,
        "locality": h.locality,
        "pincode": h.pincode,
        "phone": h.phone,
        "website": h.website,
        "opening_hours_raw": h.opening_hours_raw,
        "emergency_tag": h.emergency_tag,
        "operator_type": h.operator_type,
        "specialties": h.specialties or [],
        "data_source": data_source,
        "verification_status": verification_status,
        "is_demo": is_demo,
        "queue_is_simulated": queue_is_simulated,
        "demo_label": (h.raw_tags or {}).get("demo_label") or ("DEMO MODE" if is_demo else None),
        "current_queue_length": metrics.get("current_queue_length") if metrics else None,
        "estimated_wait_minutes": metrics.get("estimated_wait_minutes") if metrics else None,
        "avg_consultation_minutes": metrics.get("avg_consultation_minutes") if metrics else None,
        "departments_count": departments_count if is_onboarded else 0,
        "doctors_count": doctors_count if is_onboarded else 0,
    }


@router.get("/api/v1/hospitals/nearby")
async def nearby_hospitals(
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    radius_km: float = Query(default=15.0, gt=0.2, le=25.0),
    facility_type: str | None = Query(default=None, alias="type", pattern="^(hospital|clinic)$"),
    onboarded: bool | None = Query(default=None),
    locality: str | None = Query(default=None, max_length=120),
    pincode: str | None = Query(default=None, max_length=20),
    q: str | None = Query(default=None, max_length=120),
    operator_type: str | None = Query(default=None, max_length=64),
    emergency_only: bool = Query(default=False),
    limit: int = Query(default=60, ge=1, le=150),
    _rl=Depends(RateLimitDependency(scope="nearby", window_seconds=60)),
    db: AsyncSession = Depends(get_db),
):
    """Hyperlocal hospital discovery. Uses PostGIS ST_DWithin on PostgreSQL; Haversine in SQLite tests."""
    region_cfg = load_region_config()
    max_r = float(region_cfg.get("max_search_radius_km", 25.0))
    clamped_radius = min(radius_km, max_r)

    if (lat is None) != (lon is None):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Both lat and lon must be supplied together.")

    is_pg = db.bind is not None and db.bind.dialect.name == "postgresql"
    results: list[tuple[Hospital, float | None]] = []

    if lat is not None and lon is not None and is_pg:
        # Real PostGIS spatial filter + distance ordering
        radius_m = clamped_radius * 1000.0
        sql = text(
            """
            SELECT id, ST_Distance(location, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) / 1000.0 AS dist_km
            FROM hospitals
            WHERE deleted_at IS NULL
              AND duplicate_of_id IS NULL
              AND needs_review = false
              AND is_active = true
              AND location IS NOT NULL
              AND ST_DWithin(location, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :radius_m)
            ORDER BY (onboarding_state = 'ONBOARDED') DESC, dist_km ASC
            LIMIT :lim
            """
        )
        rows = (await db.execute(sql, {"lat": lat, "lon": lon, "radius_m": radius_m, "lim": limit * 2})).all()
        ids = [r[0] for r in rows]
        dist_map = {r[0]: float(r[1]) for r in rows}
        if ids:
            hosp_rows = (await db.execute(select(Hospital).where(Hospital.id.in_(ids)))).scalars().all()
            by_id = {h.id: h for h in hosp_rows}
            for hid in ids:
                h = by_id.get(hid)
                if h is not None:
                    results.append((h, dist_map[hid]))
    else:
        stmt = select(Hospital).where(
            Hospital.deleted_at.is_(None),
            Hospital.duplicate_of_id.is_(None),
            Hospital.needs_review.is_(False),
            Hospital.is_active.is_(True),
        )
        if locality:
            stmt = stmt.where(Hospital.locality.ilike(f"%{locality.strip()}%"))
        if pincode:
            stmt = stmt.where(Hospital.pincode == pincode.strip())
        hospitals = (await db.execute(stmt)).scalars().all()
        for h in hospitals:
            dist = None
            if lat is not None and lon is not None and h.latitude is not None and h.longitude is not None:
                dist = haversine_km(lat, lon, h.latitude, h.longitude)
                if dist > clamped_radius:
                    continue
            results.append((h, dist))

    search_term = q.strip().lower() if q and q.strip() else None
    filtered: list[tuple[Hospital, float | None]] = []
    for h, dist in results:
        if facility_type and h.facility_type != facility_type:
            continue
        if onboarded is True and h.onboarding_state != OnboardingState.ONBOARDED.value:
            continue
        if onboarded is False and h.onboarding_state == OnboardingState.ONBOARDED.value:
            continue
        if locality and (not h.locality or locality.lower() not in h.locality.lower()):
            continue
        if pincode and h.pincode != pincode.strip():
            continue
        if search_term:
            haystack = " ".join(
                part for part in (h.name, h.name_ta, h.address_text, h.locality, h.pincode) if part
            ).lower()
            if search_term not in haystack:
                continue
        if operator_type and (not h.operator_type or h.operator_type.lower() != operator_type.lower()):
            continue
        if emergency_only and (not h.emergency_tag or h.emergency_tag.lower() != "yes"):
            continue
        filtered.append((h, dist))

    filtered.sort(
        key=lambda item: (
            0 if item[0].onboarding_state == OnboardingState.ONBOARDED.value else 1,
            item[1] if item[1] is not None else 9999.0,
            item[0].name.lower(),
        )
    )
    page = filtered[:limit]
    onboarded_ids = [h.id for h, _ in page if h.onboarding_state == OnboardingState.ONBOARDED.value]

    dept_stats: dict[uuid.UUID, tuple[int, float]] = {}
    doc_counts: dict[uuid.UUID, int] = {}
    waiting_counts: dict[uuid.UUID, int] = {}

    if onboarded_ids:
        dept_rows = (
            await db.execute(
                select(
                    Department.hospital_id,
                    func.count(Department.id),
                    func.avg(Department.avg_consultation_minutes),
                )
                .where(
                    Department.hospital_id.in_(onboarded_ids),
                    Department.is_active.is_(True),
                    Department.deleted_at.is_(None),
                )
                .group_by(Department.hospital_id)
            )
        ).all()
        for hid, cnt, avg_min in dept_rows:
            dept_stats[hid] = (int(cnt), float(avg_min or 12.0))

        doc_rows = (
            await db.execute(
                select(Doctor.hospital_id, func.count(Doctor.id))
                .where(
                    Doctor.hospital_id.in_(onboarded_ids),
                    Doctor.deleted_at.is_(None),
                    Doctor.is_available.is_(True),
                )
                .group_by(Doctor.hospital_id)
            )
        ).all()
        for hid, cnt in doc_rows:
            doc_counts[hid] = int(cnt)

        wait_rows = (
            await db.execute(
                select(QueueToken.hospital_id, func.count(QueueToken.id))
                .where(
                    QueueToken.hospital_id.in_(onboarded_ids),
                    QueueToken.status == TokenStatus.WAITING.value,
                )
                .group_by(QueueToken.hospital_id)
            )
        ).all()
        for hid, cnt in wait_rows:
            waiting_counts[hid] = int(cnt)

    sim_enabled = is_demo_simulation_enabled()
    items = []
    for h, d in page:
        if h.onboarding_state == OnboardingState.ONBOARDED.value:
            d_cnt, avg_min = dept_stats.get(h.id, (0, 12.0))
            docs_cnt = doc_counts.get(h.id, 1)
            real_waiting = waiting_counts.get(h.id, 0)
            is_demo = bool((h.raw_tags or {}).get("is_demo", False))
            if sim_enabled and is_demo:
                q_metrics = get_simulated_queue_metrics(
                    hospital_slug=h.slug,
                    avg_consultation_minutes=avg_min,
                    real_waiting_count=real_waiting,
                    doctors_count=docs_cnt,
                )
            else:
                q_metrics = {
                    "current_queue_length": real_waiting,
                    "estimated_wait_minutes": int(round((real_waiting * avg_min) / max(1, docs_cnt))),
                    "avg_consultation_minutes": round(avg_min, 1),
                }
            items.append(
                _serialize_hospital_card(
                    h,
                    d,
                    queue_metrics=q_metrics,
                    departments_count=d_cnt,
                    doctors_count=docs_cnt,
                )
            )
        else:
            items.append(_serialize_hospital_card(h, d))

    return {
        "region": region_cfg.get("region_id", "chennai"),
        "radius_km": clamped_radius,
        "attribution": "© OpenStreetMap contributors",
        "count": len(items),
        "hospitals": items,
        "empty_hint": (
            "No facilities matched your filters. Try clearing filters or searching another Chennai locality."
            if not items
            else None
        ),
    }


@router.get("/api/v1/hospitals/localities")
async def list_localities(db: AsyncSession = Depends(get_db)):
    async def _load():
        rows = (
            await db.execute(
                select(Hospital.locality, Hospital.pincode, func.count(Hospital.id))
                .where(
                    Hospital.deleted_at.is_(None),
                    Hospital.needs_review.is_(False),
                    Hospital.is_active.is_(True),
                )
                .group_by(Hospital.locality, Hospital.pincode)
            )
        ).all()
        localities = sorted({r[0] for r in rows if r[0]})
        pincodes = sorted({r[1] for r in rows if r[1]})
        return {"localities": localities, "pincodes": pincodes}

    data, _ = await cache_aside("hospitals:localities", ttl_seconds=60, loader=_load)
    if not data.get("localities"):
        # Avoid serving stale empty cache after seeding
        data = await _load()
    return data


@router.get("/api/v1/hospitals/search")
async def search_place(
    q: str = Query(min_length=2, max_length=120),
    _rl=Depends(RateLimitDependency(scope="place_search", limit=30, window_seconds=60)),
):
    """Explicit-submit Nominatim proxy (never autocomplete)."""
    results = await geocode_nominatim(q)
    return {"query": q, "results": results, "attribution": "© OpenStreetMap contributors"}


@router.get("/api/v1/hospitals/{hospital_id}")
async def get_hospital_detail(hospital_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    h = (await db.execute(select(Hospital).where(Hospital.id == hospital_id, Hospital.deleted_at.is_(None)))).scalar_one_or_none()
    if h is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found.")

    card = _serialize_hospital_card(h)
    join_count = (
        await db.execute(select(func.count(HospitalJoinRequest.id)).where(HospitalJoinRequest.hospital_id == hospital_id))
    ).scalar_one()
    card["join_request_count"] = int(join_count)

    # Honesty guarantee: DISCOVERED/CLAIMED hospitals NEVER expose departments, doctors, or wait estimates.
    if h.onboarding_state != OnboardingState.ONBOARDED.value:
        card["departments"] = []
        card["doctors"] = []
        return card

    async def _load_onboarded_ops():
        depts = (
            await db.execute(
                select(Department).where(
                    Department.hospital_id == hospital_id,
                    Department.is_active.is_(True),
                    Department.deleted_at.is_(None),
                )
            )
        ).scalars().all()
        doctors = (
            await db.execute(
                select(Doctor, User.full_name)
                .join(User, Doctor.user_id == User.id)
                .where(Doctor.hospital_id == hospital_id, Doctor.deleted_at.is_(None))
            )
        ).all()
        doc_links = (
            await db.execute(
                select(DoctorDepartment).where(DoctorDepartment.doctor_id.in_([d.id for d, _ in doctors]))
            )
        ).scalars().all() if doctors else []

        estimator = get_estimator()
        sim_enabled = is_demo_simulation_enabled()
        is_demo = bool(getattr(h, "is_demo", False) or (h.raw_tags or {}).get("is_demo", False))
        dept_cards = []
        now_iso = datetime.now(timezone.utc).isoformat()
        for dept in depts:
            dept_doc_ids = {l.doctor_id for l in doc_links if l.department_id == dept.id}
            dept_docs = [d for d, _ in doctors if d.id in dept_doc_ids] if dept_doc_ids else [d for d, _ in doctors]
            avail_docs = sum(
                1
                for d in dept_docs
                if d.is_available and d.availability_status in {DoctorAvailabilityStatus.AVAILABLE.value, DoctorAvailabilityStatus.IN_CONSULTATION.value}
            )
            on_break = sum(1 for d in dept_docs if d.availability_status == DoctorAvailabilityStatus.ON_BREAK.value)
            real_waiting = int(
                (
                    await db.execute(
                        select(func.count(QueueToken.id)).where(
                            QueueToken.department_id == dept.id,
                            QueueToken.status.in_([TokenStatus.WAITING.value, TokenStatus.CHECKED_IN.value]),
                        )
                    )
                ).scalar_one()
            )
            active_tok = (
                await db.execute(
                    select(QueueToken.token_number)
                    .where(
                        QueueToken.department_id == dept.id,
                        QueueToken.status.in_([TokenStatus.IN_CONSULTATION.value, TokenStatus.CALLED.value]),
                    )
                    .order_by(desc(QueueToken.updated_at))
                    .limit(1)
                )
            ).scalar_one_or_none()

            if sim_enabled and is_demo:
                sim = get_simulated_department_metrics(
                    hospital_slug=h.slug,
                    dept_code=dept.code,
                    avg_consultation_minutes=dept.avg_consultation_minutes,
                    real_waiting_count=real_waiting,
                    real_current_token=active_tok,
                    doctors_count=max(1, avail_docs),
                )
                effective_waiting = int(sim["waiting_count"])
                current_token_number = str(sim["current_token_number"])
                queue_status = str(sim["queue_status"])
                last_updated_at = str(sim["last_updated_at"])
                dept_is_simulated = True
            else:
                effective_waiting = real_waiting
                current_token_number = active_tok
                queue_status = "BUSY" if real_waiting >= 12 else ("OPEN" if avail_docs > 0 else "PAUSED")
                last_updated_at = now_iso
                dept_is_simulated = False

            est = estimator.predict(
                PredictionInput(
                    patients_ahead=effective_waiting,
                    available_doctors=avail_docs,
                    avg_consultation_minutes=dept.avg_consultation_minutes,
                    doctors_on_break=on_break,
                    has_historical_data=False,
                )
            )
            dept_cards.append(
                {
                    "id": str(dept.id),
                    "name": dept.name,
                    "name_ta": dept.name_ta,
                    "code": dept.code,
                    "operating_hours": dept.operating_hours,
                    "current_token_number": current_token_number,
                    "waiting_count": effective_waiting,
                    "real_waiting_count": real_waiting,
                    "available_doctors": avail_docs,
                    "avg_consultation_minutes": round(dept.avg_consultation_minutes, 1),
                    "queue_status": queue_status,
                    "last_updated_at": last_updated_at,
                    "is_simulated": dept_is_simulated,
                    "estimated_wait": est,
                }
            )

        doc_dept_map: dict[uuid.UUID, list[str]] = {}
        for link in doc_links:
            doc_dept_map.setdefault(link.doctor_id, []).append(str(link.department_id))

        return {
            "departments": dept_cards,
            "doctors": [
                {
                    "id": str(d.id),
                    "full_name": full_name,
                    "specialization": d.specialization,
                    "availability_status": d.availability_status,
                    "is_available": d.is_available,
                    "status_reason": d.status_reason,
                    "department_ids": doc_dept_map.get(d.id, []),
                }
                for d, full_name in doctors
            ],
        }

    ops, _ = await cache_aside(f"hospital:ops:{hospital_id}", ttl_seconds=15, loader=_load_onboarded_ops)
    card.update(ops)
    card["queue_policies"] = h.queue_policies
    return card


@router.get("/api/v1/hospitals/{hospital_id}/eta")
async def get_hospital_eta(
    hospital_id: uuid.UUID,
    origin_lat: float = Query(ge=-90.0, le=90.0),
    origin_lon: float = Query(ge=-180.0, le=180.0),
    db: AsyncSession = Depends(get_db),
):
    h = (await db.execute(select(Hospital).where(Hospital.id == hospital_id))).scalar_one_or_none()
    if h is None or h.latitude is None or h.longitude is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital coordinates unavailable.")
    eta = await fetch_osrm_eta_minutes(origin_lat, origin_lon, h.latitude, h.longitude)
    straight = round(haversine_km(origin_lat, origin_lon, h.latitude, h.longitude), 2)
    return {"hospital_id": str(hospital_id), "straight_line_km": straight, "road_eta": eta}


@router.post("/api/v1/hospitals/{hospital_id}/join-request", status_code=status.HTTP_201_CREATED)
async def request_hospital_join(
    hospital_id: uuid.UUID,
    payload: JoinRequestCreate,
    request: Request,
    _rl=Depends(RateLimitDependency(scope="join_request", limit=5, window_seconds=3600)),
    user: AuthContext | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    h = (await db.execute(select(Hospital).where(Hospital.id == hospital_id, Hospital.deleted_at.is_(None)))).scalar_one_or_none()
    if h is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found.")
    if h.onboarding_state == OnboardingState.ONBOARDED.value:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Hospital is already onboarded.")

    if user is not None:
        existing = (
            await db.execute(
                select(HospitalJoinRequest).where(
                    HospitalJoinRequest.hospital_id == hospital_id,
                    HospitalJoinRequest.requester_user_id == user.user_id,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return {"status": "already_recorded", "hospital_id": str(hospital_id)}

    req_row = HospitalJoinRequest(
        hospital_id=hospital_id,
        requester_user_id=user.user_id if user else None,
        ip_hash=hash_ip(client_ip_from_request(request)),
        note=payload.note,
    )
    db.add(req_row)
    await db.commit()
    return {"status": "recorded", "hospital_id": str(hospital_id)}


@router.post("/api/v1/hospitals/{hospital_id}/claim")
async def claim_hospital(
    hospital_id: uuid.UUID,
    payload: ClaimHospitalRequest,
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    h = (await db.execute(select(Hospital).where(Hospital.id == hospital_id))).scalar_one_or_none()
    if h is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found.")
    if h.onboarding_state == OnboardingState.ONBOARDED.value:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Hospital already onboarded.")
    h.onboarding_state = OnboardingState.CLAIMED.value
    db.add(
        AuditLog(
            hospital_id=hospital_id,
            actor_user_id=ctx.user_id,
            action="hospital.claim",
            resource_type="hospital",
            resource_id=str(hospital_id),
            details={"contact_email": payload.contact_email, "representative": payload.representative_name, "notes": payload.notes},
        )
    )
    await db.commit()
    await cache_invalidate_prefix(f"hospital:ops:{hospital_id}")
    return {"hospital_id": str(hospital_id), "onboarding_state": h.onboarding_state}


@router.post("/api/v1/admin/hospitals/{hospital_id}/approve")
async def approve_hospital_onboarding(
    hospital_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(RoleName.SUPER_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    h = (await db.execute(select(Hospital).where(Hospital.id == hospital_id))).scalar_one_or_none()
    if h is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found.")
    h.onboarding_state = OnboardingState.ONBOARDED.value
    h.needs_review = False
    db.add(
        AuditLog(
            hospital_id=hospital_id,
            actor_user_id=ctx.user_id,
            action="hospital.approve_onboarding",
            resource_type="hospital",
            resource_id=str(hospital_id),
        )
    )
    await db.commit()
    await cache_invalidate_prefix(f"hospital:ops:{hospital_id}")
    return {"hospital_id": str(hospital_id), "onboarding_state": h.onboarding_state}


@router.get("/api/v1/admin/hospitals/duplicates")
async def list_needs_review_hospitals(
    _ctx: AuthContext = Depends(require_roles(RoleName.SUPER_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(select(Hospital).where(Hospital.needs_review.is_(True), Hospital.duplicate_of_id.is_(None)).limit(100))
    ).scalars().all()
    return {"items": [_serialize_hospital_card(h) for h in rows]}


@router.post("/api/v1/admin/hospitals/merge")
async def merge_duplicate_hospital(
    duplicate_id: uuid.UUID,
    canonical_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(RoleName.SUPER_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    dup = (await db.execute(select(Hospital).where(Hospital.id == duplicate_id))).scalar_one_or_none()
    canon = (await db.execute(select(Hospital).where(Hospital.id == canonical_id))).scalar_one_or_none()
    if dup is None or canon is None or dup.id == canon.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid duplicate or canonical hospital.")
    dup.duplicate_of_id = canon.id
    dup.needs_review = False
    db.add(
        AuditLog(
            hospital_id=canon.id,
            actor_user_id=ctx.user_id,
            action="hospital.merge_duplicate",
            resource_type="hospital",
            resource_id=str(dup.id),
            details={"canonical_id": str(canon.id)},
        )
    )
    await db.commit()
    return {"merged_id": str(dup.id), "canonical_id": str(canon.id)}


@router.post("/api/v1/admin/etl/run")
async def trigger_overpass_etl(
    mode: str = Query(default="bbox", pattern="^(bbox|admin_area)$"),
    ctx: AuthContext = Depends(require_roles(RoleName.SUPER_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    snap_dir = Path(__file__).resolve().parents[3] / "ml" / "datasets" / "snapshots"
    run = await run_chennai_etl(db, mode=mode, snapshot_dir=snap_dir)
    await cache_invalidate_prefix("hospitals:localities")
    db.add(
        AuditLog(
            actor_user_id=ctx.user_id,
            action="etl.overpass_run",
            resource_type="etl_run",
            resource_id=str(run.id),
            details={"mode": mode, "counts": run.counts},
        )
    )
    await db.commit()
    return {"id": str(run.id), "status": run.status, "counts": run.counts}


@router.get("/api/v1/admin/etl/runs")
async def list_etl_runs(
    _ctx: AuthContext = Depends(require_roles(RoleName.SUPER_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    runs = (await db.execute(select(EtlRun).order_by(desc(EtlRun.started_at)).limit(25))).scalars().all()
    return {
        "runs": [
            {
                "id": str(r.id),
                "source": r.source,
                "region_id": r.region_id,
                "status": r.status,
                "started_at": r.started_at.isoformat(),
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                "counts": r.counts,
                "error": r.error,
            }
            for r in runs
        ]
    }


@router.get("/api/v1/hospitals/{hospital_id}/departments")
async def list_departments(hospital_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    hospital = (await db.execute(select(Hospital).where(Hospital.id == hospital_id))).scalar_one_or_none()
    if hospital is None or hospital.onboarding_state != OnboardingState.ONBOARDED.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Departments are available only for onboarded hospitals.")

    async def _load():
        depts = (
            await db.execute(
                select(Department).where(Department.hospital_id == hospital_id, Department.deleted_at.is_(None))
            )
        ).scalars().all()
        return {
            "departments": [
                {
                    "id": str(d.id),
                    "name": d.name,
                    "name_ta": d.name_ta,
                    "code": d.code,
                    "operating_hours": d.operating_hours,
                    "avg_consultation_minutes": d.avg_consultation_minutes,
                    "max_concurrent_doctors": d.max_concurrent_doctors,
                    "is_active": d.is_active,
                }
                for d in depts
            ]
        }

    data, _ = await cache_aside(f"hospital:depts:{hospital_id}", ttl_seconds=60, loader=_load)
    return data


@router.post("/api/v1/hospitals/{hospital_id}/departments", status_code=status.HTTP_201_CREATED)
async def create_department(
    hospital_id: uuid.UUID,
    payload: DepartmentCreateRequest,
    ctx: AuthContext = Depends(require_roles(RoleName.SUPER_ADMIN.value, RoleName.HOSPITAL_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    enforce_hospital_tenant(ctx, hospital_id)
    hospital = (await db.execute(select(Hospital).where(Hospital.id == hospital_id))).scalar_one_or_none()
    if hospital is None or hospital.onboarding_state != OnboardingState.ONBOARDED.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hospital must be ONBOARDED.")

    dept = Department(
        hospital_id=hospital_id,
        name=payload.name.strip(),
        name_ta=payload.name_ta,
        code=payload.code.strip().upper(),
        avg_consultation_minutes=payload.avg_consultation_minutes,
        max_concurrent_doctors=payload.max_concurrent_doctors,
        operating_hours=payload.operating_hours or {"open": "08:00", "close": "20:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]},
    )
    db.add(dept)
    await db.commit()
    await cache_invalidate_prefix(f"hospital:depts:{hospital_id}")
    await cache_invalidate_prefix(f"hospital:ops:{hospital_id}")
    return {"id": str(dept.id), "name": dept.name, "code": dept.code}


@router.patch("/api/v1/hospitals/{hospital_id}/policies")
async def update_hospital_policies(
    hospital_id: uuid.UUID,
    payload: PolicyUpdateRequest,
    ctx: AuthContext = Depends(require_roles(RoleName.SUPER_ADMIN.value, RoleName.HOSPITAL_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    enforce_hospital_tenant(ctx, hospital_id)
    h = (await db.execute(select(Hospital).where(Hospital.id == hospital_id))).scalar_one_or_none()
    if h is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found.")
    policies = dict(h.queue_policies or {})
    if payload.allow_patient_cancel is not None:
        policies["allow_patient_cancel"] = payload.allow_patient_cancel
    if payload.max_daily_tokens_per_dept is not None:
        policies["max_daily_tokens_per_dept"] = payload.max_daily_tokens_per_dept
    if payload.public_display_enabled is not None:
        policies["public_display_enabled"] = payload.public_display_enabled
    h.queue_policies = policies
    db.add(
        AuditLog(
            hospital_id=hospital_id,
            actor_user_id=ctx.user_id,
            action="hospital.policy_update",
            resource_type="hospital",
            resource_id=str(hospital_id),
            details=policies,
        )
    )
    await db.commit()
    await cache_invalidate_prefix(f"hospital:ops:{hospital_id}")
    return {"hospital_id": str(hospital_id), "queue_policies": h.queue_policies}


@router.patch("/api/v1/doctors/me/availability")
async def update_my_availability(
    payload: DoctorAvailabilityUpdate,
    ctx: AuthContext = Depends(require_roles(RoleName.DOCTOR.value)),
    db: AsyncSession = Depends(get_db),
):
    doctor = (await db.execute(select(Doctor).where(Doctor.user_id == ctx.user_id))).scalar_one_or_none()
    if doctor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile not found.")
    doctor.availability_status = payload.availability_status
    doctor.is_available = payload.availability_status in {
        DoctorAvailabilityStatus.AVAILABLE.value,
        DoctorAvailabilityStatus.IN_CONSULTATION.value,
    }
    doctor.status_reason = payload.status_reason
    await db.commit()
    await cache_invalidate_prefix(f"hospital:ops:{doctor.hospital_id}")
    redis = await get_redis()
    await redis.publish(
        f"carequeue:ws:hospital:{doctor.hospital_id}",
        f'{{"event":"doctor_availability_changed","doctor_id":"{doctor.id}","status":"{doctor.availability_status}"}}',
    )
    return {
        "doctor_id": str(doctor.id),
        "availability_status": doctor.availability_status,
        "is_available": doctor.is_available,
        "status_reason": doctor.status_reason,
    }


# ---------------------------------------------------------------------------
# Google Maps Configuration endpoint
# ---------------------------------------------------------------------------

@router.get("/api/v1/config/maps")
async def get_maps_config():
    """Return the browser-restricted Google Maps API key so the frontend can
    load the Maps JavaScript API without hardcoding the key.
    The server-side key (google_maps_api_key) is NEVER returned here.
    """
    settings = get_settings()
    return {
        "browser_api_key": settings.google_maps_browser_api_key or "",
        "has_google_maps": bool(settings.google_maps_browser_api_key),
        "has_places_api": bool(settings.google_maps_api_key),
    }


# ---------------------------------------------------------------------------
# Google Places API proxy endpoints
# ---------------------------------------------------------------------------

@router.get("/api/v1/places/nearby")
async def places_nearby(
    lat: float = Query(ge=-90.0, le=90.0),
    lon: float = Query(ge=-180.0, le=180.0),
    radius_km: float = Query(default=5.0, gt=0.0, le=10.0),
    place_type: str = Query(default="hospital", pattern="^(hospital|doctor|pharmacy|health)$"),
    _rl=Depends(RateLimitDependency(scope="places_nearby", limit=30, window_seconds=60)),
    db: AsyncSession = Depends(get_db),
):
    """Proxy Google Places API Nearby Search (New) and cross-reference results
    against CareQueue-registered hospitals so the frontend knows which facilities
    have live queue integration.

    If GOOGLE_MAPS_API_KEY is not configured, returns an empty list with a hint.
    """
    settings = get_settings()
    if not settings.google_maps_api_key:
        return {
            "source": "google_places",
            "count": 0,
            "places": [],
            "hint": "Google Places API is not configured. Set GOOGLE_MAPS_API_KEY in .env to enable real-time nearby discovery.",
        }

    radius_m = radius_km * 1000.0
    place_types = [place_type]
    if place_type == "hospital":
        place_types = ["hospital", "doctor"]

    cache_key = f"places:nearby:{round(lat, 3)}:{round(lon, 3)}:{radius_km}:{place_type}"
    ttl = max(30, int(settings.google_places_cache_ttl_seconds))

    async def _fetch_places():
        res = await search_nearby_places(lat, lon, radius_m=radius_m, place_types=place_types)
        return {"places": res}

    cached, _ = await cache_aside(cache_key, ttl_seconds=ttl, loader=_fetch_places)
    places = [dict(p) for p in cached.get("places", [])]

    if places:
        # Cross-reference against CareQueue hospitals by google_place_id column
        # (if it exists) or by fuzzy name proximity
        all_hospitals = (
            await db.execute(
                select(Hospital).where(
                    Hospital.deleted_at.is_(None),
                    Hospital.is_active.is_(True),
                )
            )
        ).scalars().all()

        # Build a quick lookup by name (lowercase) for fuzzy matching
        name_to_hospital: dict[str, Hospital] = {}
        for h in all_hospitals:
            name_to_hospital[h.name.lower().strip()] = h

        # Also check google_place_id column if it exists
        place_id_to_hospital: dict[str, Hospital] = {}
        for h in all_hospitals:
            gp_id = getattr(h, "google_place_id", None) or (h.raw_tags or {}).get("google_place_id")
            if gp_id:
                place_id_to_hospital[gp_id] = h

        for place in places:
            matched: Hospital | None = None
            # 1. Exact place_id match
            if place["place_id"] in place_id_to_hospital:
                matched = place_id_to_hospital[place["place_id"]]
            # 2. Fuzzy name match (exact lowercase)
            elif place["name"].lower().strip() in name_to_hospital:
                matched = name_to_hospital[place["name"].lower().strip()]

            if matched:
                place["carequeue_hospital_id"] = str(matched.id)
                place["carequeue_onboarding_state"] = matched.onboarding_state
                place["live_queue_enabled"] = matched.onboarding_state == OnboardingState.ONBOARDED.value
                place["carequeue_slug"] = matched.slug
            else:
                place["live_queue_enabled"] = False
                place["status_message"] = "Queue integration unavailable at this facility"

    return {
        "source": "google_places",
        "count": len(places),
        "places": places,
        "attribution": "Powered by Google Maps Platform",
    }


@router.get("/api/v1/places/{place_id:path}")
async def place_details(
    place_id: str,
    _rl=Depends(RateLimitDependency(scope="place_details", limit=60, window_seconds=60)),
    db: AsyncSession = Depends(get_db),
):
    """Proxy Google Place Details (New) for a single place.

    Cross-references against CareQueue-registered hospitals.
    """
    settings = get_settings()
    if not settings.google_maps_api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google Places API is not configured on this server.",
        )

    place = await get_place_details(place_id)
    if place is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Place not found or Places API error.")

    # Cross-reference with CareQueue
    all_hospitals = (
        await db.execute(
            select(Hospital).where(
                Hospital.deleted_at.is_(None),
                Hospital.is_active.is_(True),
            )
        )
    ).scalars().all()

    name_to_hospital = {h.name.lower().strip(): h for h in all_hospitals}
    place_id_to_hospital = {}
    for h in all_hospitals:
        gp_id = getattr(h, "google_place_id", None) or (h.raw_tags or {}).get("google_place_id")
        if gp_id:
            place_id_to_hospital[gp_id] = h

    matched: Hospital | None = place_id_to_hospital.get(place_id) or name_to_hospital.get(place["name"].lower().strip())
    if matched:
        place["carequeue_hospital_id"] = str(matched.id)
        place["carequeue_onboarding_state"] = matched.onboarding_state
        place["live_queue_enabled"] = matched.onboarding_state == OnboardingState.ONBOARDED.value
        place["carequeue_slug"] = matched.slug
    else:
        place["live_queue_enabled"] = False
        place["status_message"] = "Queue integration unavailable at this facility"

    return place
