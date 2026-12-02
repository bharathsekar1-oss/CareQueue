from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from services.notification.router import create_and_send_notification
from services.prediction.estimator import PredictionInput, get_estimator
from shared.cache import cache_invalidate_prefix
from shared.circuit_breaker import ResilientHttpClient
from shared.config import get_settings
from shared.database import get_db
from shared.demo_simulator import is_demo_simulation_enabled
from shared.models import (
    AuditLog,
    Consultation,
    Department,
    Doctor,
    DoctorAvailabilityStatus,
    EmergencyOverride,
    Hospital,
    OnboardingState,
    Patient,
    PredictionRecord,
    PriorityLevel,
    QueueEvent,
    QueueToken,
    RoleName,
    TokenStatus,
    User,
)
from shared.rate_limiter import RateLimitDependency
from shared.redis_client import get_redis
from shared.security import AuthContext, enforce_hospital_tenant, get_current_user, require_roles
from shared.telemetry import QUEUE_LENGTH_GAUGE, WS_ACTIVE_CONNECTIONS

router = APIRouter(tags=["queues"])
_SQLITE_DEPT_LOCKS: dict[tuple[str, str], asyncio.Lock] = {}


def _get_sqlite_dept_lock(hospital_id: uuid.UUID, department_id: uuid.UUID) -> asyncio.Lock:
    key = (str(hospital_id), str(department_id))
    lock = _SQLITE_DEPT_LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _SQLITE_DEPT_LOCKS[key] = lock
    return lock


class TokenGenerateRequest(BaseModel):
    hospital_id: uuid.UUID
    department_id: uuid.UUID
    doctor_id: uuid.UUID | None = None
    patient_id: uuid.UUID | None = None
    book_only: bool = False


class WalkInTokenRequest(BaseModel):
    hospital_id: uuid.UUID
    department_id: uuid.UUID
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=32)


class EmergencyOverrideRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


class StaffCorrectionRequest(BaseModel):
    status: str = Field(pattern="^(WAITING|CALLED|IN_CONSULTATION|COMPLETED|CANCELLED|NO_SHOW)$")
    reason: str = Field(min_length=5, max_length=500)


def _ws_channel(hospital_id: uuid.UUID) -> str:
    return f"carequeue:ws:hospital:{hospital_id}"


async def _broadcast_queue_event(hospital_id: uuid.UUID, department_id: uuid.UUID, event: str, payload: dict[str, Any]) -> None:
    redis = await get_redis()
    msg = json.dumps(
        {
            "event": event,
            "hospital_id": str(hospital_id),
            "department_id": str(department_id),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **payload,
        },
        default=str,
    )
    await redis.publish(_ws_channel(hospital_id), msg)
    await cache_invalidate_prefix(f"hospital:ops:{hospital_id}")
    await cache_invalidate_prefix(f"analytics:summary:{hospital_id}")


async def _predict_wait_resilient(
    db: AsyncSession,
    *,
    hospital_id: uuid.UUID,
    department: Department,
    patients_ahead: int,
    emergency_ahead: int,
) -> dict[str, Any]:
    doctors = (
        await db.execute(select(Doctor).where(Doctor.hospital_id == hospital_id, Doctor.deleted_at.is_(None)))
    ).scalars().all()
    avail_docs = sum(
        1
        for d in doctors
        if d.is_available and d.availability_status in {DoctorAvailabilityStatus.AVAILABLE.value, DoctorAvailabilityStatus.IN_CONSULTATION.value}
    )
    on_break = sum(1 for d in doctors if d.availability_status == DoctorAvailabilityStatus.ON_BREAK.value)
    hist_count = (
        await db.execute(
            select(func.count(Consultation.id)).where(
                Consultation.department_id == department.id,
                Consultation.duration_minutes.is_not(None),
            )
        )
    ).scalar_one()
    has_history = int(hist_count) >= 10

    req_payload = {
        "hospital_id": str(hospital_id),
        "department_id": str(department.id),
        "patients_ahead": patients_ahead,
        "available_doctors": avail_docs,
        "avg_consultation_minutes": department.avg_consultation_minutes,
        "emergency_ahead": emergency_ahead,
        "doctors_on_break": on_break,
        "has_historical_data": has_history,
    }

    settings = get_settings()
    client = ResilientHttpClient("prediction-service", settings.prediction_service_url)

    def _baseline_fallback(_exc: Exception) -> dict[str, Any]:
        return get_estimator().estimate_baseline(
            PredictionInput(
                patients_ahead=patients_ahead,
                available_doctors=avail_docs,
                avg_consultation_minutes=department.avg_consultation_minutes,
                emergency_ahead=emergency_ahead,
                doctors_on_break=on_break,
                has_historical_data=has_history,
            )
        )

    # In single-process tests or when configured to local, circuit breaker still governs HTTP path cleanly.
    return await client.post_json("/api/v1/predictions/estimate", req_payload, fallback=_baseline_fallback)


async def _recompute_waiting_estimates(db: AsyncSession, hospital_id: uuid.UUID, department: Department) -> list[QueueToken]:
    waiting_tokens = (
        await db.execute(
            select(QueueToken)
            .where(
                QueueToken.hospital_id == hospital_id,
                QueueToken.department_id == department.id,
                QueueToken.status == TokenStatus.WAITING.value,
            )
            .order_by(desc(QueueToken.priority_rank), asc(QueueToken.sequence_number))
        )
    ).scalars().all()

    QUEUE_LENGTH_GAUGE.labels(str(hospital_id), str(department.id)).set(len(waiting_tokens))
    now = datetime.now(timezone.utc)
    emergency_seen = 0
    for idx, tok in enumerate(waiting_tokens):
        pred = await _predict_wait_resilient(
            db,
            hospital_id=hospital_id,
            department=department,
            patients_ahead=idx,
            emergency_ahead=emergency_seen,
        )
        tok.estimated_wait_minutes = pred["estimated_wait_minutes"]
        tok.estimated_wait_min = pred["wait_min"]
        tok.estimated_wait_max = pred["wait_max"]
        tok.prediction_method = pred["method"]
        tok.last_predicted_at = now
        if tok.priority_level == PriorityLevel.EMERGENCY.value:
            emergency_seen += 1
    return waiting_tokens


def _serialize_token(
    tok: QueueToken,
    position: int | None = None,
    patients_ahead: int | None = None,
    department_name: str | None = None,
    hospital_name: str | None = None,
    hospital_address: str | None = None,
    doctor_name: str | None = None,
    is_demo: bool = False,
) -> dict:
    return {
        "id": str(tok.id),
        "hospital_id": str(tok.hospital_id),
        "hospital_name": hospital_name,
        "hospital_address": hospital_address,
        "department_id": str(tok.department_id),
        "department_name": department_name,
        "patient_id": str(tok.patient_id),
        "doctor_id": str(tok.doctor_id) if tok.doctor_id else None,
        "doctor_name": doctor_name,
        "token_number": tok.token_number,
        "token_date": str(tok.token_date),
        "sequence_number": tok.sequence_number,
        "status": tok.status,
        "priority_level": tok.priority_level,
        "queue_position": position,
        "patients_ahead": patients_ahead,
        "estimated_wait_minutes": tok.estimated_wait_minutes,
        "estimated_wait_min": tok.estimated_wait_min,
        "estimated_wait_max": tok.estimated_wait_max,
        "prediction_method": tok.prediction_method,
        "is_estimate": True,
        "is_demo": is_demo,
        "can_cancel": tok.status in {TokenStatus.BOOKED.value, TokenStatus.CHECKED_IN.value, TokenStatus.WAITING.value},
        "created_at": tok.created_at.isoformat() if tok.created_at else None,
        "checked_in_at": tok.checked_in_at.isoformat() if tok.checked_in_at else None,
        "last_updated_at": (tok.last_predicted_at or tok.updated_at).isoformat(),
    }


async def _create_token_atomic(
    db: AsyncSession,
    *,
    hospital_id: uuid.UUID,
    department_id: uuid.UUID,
    patient_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    doctor_id: uuid.UUID | None = None,
    checked_in: bool = False,
    book_only: bool = False,
) -> tuple[QueueToken, Department, Hospital, str | None, int]:
    hospital = (await db.execute(select(Hospital).where(Hospital.id == hospital_id))).scalar_one_or_none()
    if hospital is None or hospital.onboarding_state != OnboardingState.ONBOARDED.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Live queue is not available at this hospital yet.",
        )

    dept_stmt = select(Department).where(
        Department.id == department_id,
        Department.hospital_id == hospital_id,
        Department.is_active.is_(True),
        Department.deleted_at.is_(None),
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        dept_stmt = dept_stmt.with_for_update()
    dept = (await db.execute(dept_stmt)).scalar_one_or_none()
    if dept is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active department not found.")

    doctor_name: str | None = None
    if doctor_id is not None:
        doc_row = (
            await db.execute(
                select(Doctor, User.full_name)
                .join(User, Doctor.user_id == User.id)
                .where(
                    Doctor.id == doctor_id,
                    Doctor.hospital_id == hospital_id,
                    Doctor.deleted_at.is_(None),
                )
            )
        ).first()
        if doc_row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selected doctor not found at this hospital.")
        doc_obj, doctor_name = doc_row
        if not doc_obj.is_available:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Selected doctor is currently unavailable.")

    today = datetime.now(timezone.utc).date()
    active_statuses = [
        TokenStatus.BOOKED.value,
        TokenStatus.CHECKED_IN.value,
        TokenStatus.WAITING.value,
        TokenStatus.CALLED.value,
        TokenStatus.IN_CONSULTATION.value,
    ]
    # Facility-level duplicate prevention: one active token per patient per HOSPITAL per day
    # (not just per department). This prevents booking token at dept A, then again at dept B
    # in the same hospital on the same day.
    existing_active = (
        await db.execute(
            select(QueueToken).where(
                QueueToken.hospital_id == hospital_id,
                QueueToken.patient_id == patient_id,
                QueueToken.token_date == today,
                QueueToken.status.in_(active_statuses),
            )
        )
    ).scalar_one_or_none()
    if existing_active is not None:
        # Fetch department name for error context
        existing_dept = (await db.execute(select(Department).where(Department.id == existing_active.department_id))).scalar_one_or_none()
        existing_dept_name = existing_dept.name if existing_dept else "Unknown Department"
        # Return structured 409 so the frontend can show the existing booking info
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "ACTIVE_BOOKING_EXISTS",
                "message": f"You already have an active token ({existing_active.token_number}) at {hospital.name} today.",
                "existing_booking": {
                    "token_id": str(existing_active.id),
                    "token_number": existing_active.token_number,
                    "department_name": existing_dept_name,
                    "status": existing_active.status,
                    "created_at": existing_active.created_at.isoformat() if existing_active.created_at else None,
                },
            },
        )

    max_daily = int((hospital.queue_policies or {}).get("max_daily_tokens_per_dept", 500))
    initial_status = TokenStatus.BOOKED.value if book_only else TokenStatus.WAITING.value

    token: QueueToken | None = None
    for _attempt in range(5):
        max_seq = (
            await db.execute(
                select(func.coalesce(func.max(QueueToken.sequence_number), 0)).where(
                    QueueToken.hospital_id == hospital_id,
                    QueueToken.department_id == department_id,
                    QueueToken.token_date == today,
                )
            )
        ).scalar_one()
        next_seq = int(max_seq) + 1
        if next_seq > max_daily:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Department daily token capacity reached.")

        candidate = QueueToken(
            hospital_id=hospital_id,
            department_id=department_id,
            patient_id=patient_id,
            doctor_id=doctor_id,
            token_date=today,
            sequence_number=next_seq,
            token_number=f"{dept.code}-{next_seq:03d}",
            status=initial_status,
            priority_level=PriorityLevel.NORMAL.value,
            priority_rank=0,
            checked_in_at=datetime.now(timezone.utc) if checked_in else None,
        )
        try:
            async with db.begin_nested():
                db.add(candidate)
                await db.flush()
            token = candidate
            break
        except (IntegrityError, OperationalError):
            await asyncio.sleep(0.03 * (_attempt + 1))
            continue

    if token is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent booking conflict. Please retry.",
        )

    db.add(
        QueueEvent(
            token_id=token.id,
            hospital_id=hospital_id,
            event_type="token.booked" if book_only else "token.generated",
            from_status=None,
            to_status=initial_status,
            actor_user_id=actor_user_id,
            event_metadata={"token_number": token.token_number, "doctor_id": str(doctor_id) if doctor_id else None},
        )
    )
    db.add(
        AuditLog(
            hospital_id=hospital_id,
            actor_user_id=actor_user_id,
            action="queue.token_booked",
            resource_type="queue_token",
            resource_id=str(token.id),
            details={"token_number": token.token_number, "department_id": str(department_id), "status": initial_status},
        )
    )
    waiting = await _recompute_waiting_estimates(db, hospital_id, dept)
    if book_only:
        pos = len(waiting) + 1
        pred = await _predict_wait_resilient(
            db,
            hospital_id=hospital_id,
            department=dept,
            patients_ahead=len(waiting),
            emergency_ahead=sum(1 for t in waiting if t.priority_level == PriorityLevel.EMERGENCY.value),
        )
        token.estimated_wait_minutes = pred["estimated_wait_minutes"]
        token.estimated_wait_min = pred["wait_min"]
        token.estimated_wait_max = pred["wait_max"]
        token.prediction_method = pred["method"]
        token.last_predicted_at = datetime.now(timezone.utc)
    else:
        pos = next((i + 1 for i, t in enumerate(waiting) if t.id == token.id), 1)
    db.add(
        PredictionRecord(
            token_id=token.id,
            hospital_id=hospital_id,
            department_id=department_id,
            features={"patients_ahead": pos - 1},
            predicted_wait_minutes=token.estimated_wait_minutes or 0.0,
            wait_min=token.estimated_wait_min or 0.0,
            wait_max=token.estimated_wait_max or 0.0,
            model_name=token.prediction_method or "baseline",
        )
    )
    return token, dept, hospital, doctor_name, pos


@router.post("/api/v1/queues/tokens", status_code=status.HTTP_201_CREATED)
async def generate_token(
    payload: TokenGenerateRequest,
    _rl=Depends(RateLimitDependency(scope="token_gen", window_seconds=60, by_user=True)),
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if ctx.role == RoleName.PATIENT.value:
        patient = (await db.execute(select(Patient).where(Patient.user_id == ctx.user_id))).scalar_one_or_none()
        if patient is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient profile not found.")
        target_patient_id = patient.id
        patient_user_id = ctx.user_id
    else:
        enforce_hospital_tenant(ctx, payload.hospital_id)
        if not payload.patient_id:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="patient_id is required for staff token generation.")
        patient = (await db.execute(select(Patient).where(Patient.id == payload.patient_id))).scalar_one_or_none()
        if patient is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found.")
        target_patient_id = patient.id
        patient_user_id = patient.user_id

    is_sqlite = db.bind is not None and db.bind.dialect.name == "sqlite"
    if is_sqlite:
        async with _get_sqlite_dept_lock(payload.hospital_id, payload.department_id):
            token, dept, hospital, doctor_name, pos = await _create_token_atomic(
                db,
                hospital_id=payload.hospital_id,
                department_id=payload.department_id,
                patient_id=target_patient_id,
                actor_user_id=ctx.user_id,
                doctor_id=payload.doctor_id,
                book_only=payload.book_only,
            )
            if patient_user_id:
                await create_and_send_notification(
                    db,
                    user_id=patient_user_id,
                    hospital_id=payload.hospital_id,
                    token_id=token.id,
                    title=f"Token {token.token_number} confirmed",
                    body=f"Queue position #{pos} in {dept.name} at {hospital.name}. Estimated wait: ~{round(token.estimated_wait_minutes or 0)} min (estimate only).",
                )
            await db.commit()
    else:
        token, dept, hospital, doctor_name, pos = await _create_token_atomic(
            db,
            hospital_id=payload.hospital_id,
            department_id=payload.department_id,
            patient_id=target_patient_id,
            actor_user_id=ctx.user_id,
            doctor_id=payload.doctor_id,
            book_only=payload.book_only,
        )
        if patient_user_id:
            await create_and_send_notification(
                db,
                user_id=patient_user_id,
                hospital_id=payload.hospital_id,
                token_id=token.id,
                title=f"Token {token.token_number} confirmed",
                body=f"Queue position #{pos} in {dept.name} at {hospital.name}. Estimated wait: ~{round(token.estimated_wait_minutes or 0)} min (estimate only).",
            )
        await db.commit()
    await _broadcast_queue_event(
        payload.hospital_id,
        payload.department_id,
        "token_generated",
        {"token_id": str(token.id), "token_number": token.token_number},
    )
    is_demo = bool(getattr(hospital, "is_demo", False) or (hospital.raw_tags or {}).get("is_demo", False))
    return _serialize_token(
        token,
        position=pos,
        patients_ahead=pos - 1,
        department_name=dept.name,
        hospital_name=hospital.name,
        hospital_address=hospital.address_text,
        doctor_name=doctor_name,
        is_demo=is_demo,
    )


@router.post("/api/v1/queues/walk-in", status_code=status.HTTP_201_CREATED)
async def create_walk_in_token(
    payload: WalkInTokenRequest,
    ctx: AuthContext = Depends(require_roles(RoleName.RECEPTIONIST.value, RoleName.HOSPITAL_ADMIN.value, RoleName.SUPER_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    enforce_hospital_tenant(ctx, payload.hospital_id)
    patient_id = uuid.uuid4()
    patient = Patient(
        id=patient_id,
        hospital_id=payload.hospital_id,
        patient_code=f"WLK-{str(patient_id)[:8].upper()}",
        full_name=payload.full_name.strip(),
        phone=payload.phone,
    )
    db.add(patient)
    await db.flush()

    token, dept, hospital, doctor_name, pos = await _create_token_atomic(
        db,
        hospital_id=payload.hospital_id,
        department_id=payload.department_id,
        patient_id=patient.id,
        actor_user_id=ctx.user_id,
        checked_in=True,
    )
    db.add(
        AuditLog(
            hospital_id=payload.hospital_id,
            actor_user_id=ctx.user_id,
            action="queue.walk_in_token",
            resource_type="queue_token",
            resource_id=str(token.id),
            details={"token_number": token.token_number},
        )
    )
    await db.commit()
    await _broadcast_queue_event(
        payload.hospital_id,
        payload.department_id,
        "token_generated",
        {"token_id": str(token.id), "token_number": token.token_number},
    )
    is_demo = bool(getattr(hospital, "is_demo", False) or (hospital.raw_tags or {}).get("is_demo", False))
    return _serialize_token(
        token,
        position=pos,
        patients_ahead=pos - 1,
        department_name=dept.name,
        hospital_name=hospital.name,
        hospital_address=hospital.address_text,
        doctor_name=doctor_name,
        is_demo=is_demo,
    )


@router.get("/api/v1/queues/tokens/{token_id}")
async def get_token_status(
    token_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(
            select(QueueToken, Department.name, Patient, Hospital)
            .join(Department, QueueToken.department_id == Department.id)
            .join(Patient, QueueToken.patient_id == Patient.id)
            .join(Hospital, QueueToken.hospital_id == Hospital.id)
            .where(QueueToken.id == token_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found.")
    tok, dept_name, patient, hospital = row

    if ctx.role == RoleName.PATIENT.value and patient.user_id != ctx.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot view another patient's token.")
    if ctx.role in {RoleName.DOCTOR.value, RoleName.RECEPTIONIST.value, RoleName.HOSPITAL_ADMIN.value}:
        enforce_hospital_tenant(ctx, tok.hospital_id)

    doctor_name: str | None = None
    if tok.doctor_id:
        doctor_name = (
            await db.execute(
                select(User.full_name).join(Doctor, Doctor.user_id == User.id).where(Doctor.id == tok.doctor_id)
            )
        ).scalar_one_or_none()

    position = None
    patients_ahead = None
    if tok.status in {TokenStatus.WAITING.value, TokenStatus.CHECKED_IN.value}:
        waiting = (
            await db.execute(
                select(QueueToken.id)
                .where(
                    QueueToken.hospital_id == tok.hospital_id,
                    QueueToken.department_id == tok.department_id,
                    QueueToken.status == TokenStatus.WAITING.value,
                )
                .order_by(desc(QueueToken.priority_rank), asc(QueueToken.sequence_number))
            )
        ).scalars().all()
        if tok.id in waiting:
            idx = waiting.index(tok.id)
            position = idx + 1
            patients_ahead = idx
        elif tok.status == TokenStatus.CHECKED_IN.value:
            position = len(waiting) + 1
            patients_ahead = len(waiting)

    is_demo = bool(getattr(hospital, "is_demo", False) or (hospital.raw_tags or {}).get("is_demo", False))
    data = _serialize_token(
        tok,
        position=position,
        patients_ahead=patients_ahead,
        department_name=dept_name,
        hospital_name=hospital.name,
        hospital_address=hospital.address_text,
        doctor_name=doctor_name,
        is_demo=is_demo,
    )
    if tok.priority_level == PriorityLevel.EMERGENCY.value and ctx.role == RoleName.PATIENT.value:
        data["priority_note"] = "Called sooner by staff"
    return data


@router.post("/api/v1/queues/tokens/{token_id}/check-in")
async def check_in_token(
    token_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Transition a BOOKED token through CHECKED_IN into the active WAITING queue."""
    row = (
        await db.execute(
            select(QueueToken, Patient, Department, Hospital)
            .join(Patient, QueueToken.patient_id == Patient.id)
            .join(Department, QueueToken.department_id == Department.id)
            .join(Hospital, QueueToken.hospital_id == Hospital.id)
            .where(QueueToken.id == token_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found.")
    tok, patient, dept, hospital = row

    if ctx.role == RoleName.PATIENT.value:
        if patient.user_id != ctx.user_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot check in another patient's token.")
    else:
        enforce_hospital_tenant(ctx, tok.hospital_id)

    if tok.status not in {TokenStatus.BOOKED.value, TokenStatus.CHECKED_IN.value}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Cannot check in from status {tok.status}.")

    now = datetime.now(timezone.utc)
    prev = tok.status
    tok.checked_in_at = tok.checked_in_at or now
    tok.status = TokenStatus.WAITING.value

    db.add(
        QueueEvent(
            token_id=tok.id,
            hospital_id=tok.hospital_id,
            event_type="token.checked_in",
            from_status=prev,
            to_status=TokenStatus.CHECKED_IN.value,
            actor_user_id=ctx.user_id,
        )
    )
    db.add(
        QueueEvent(
            token_id=tok.id,
            hospital_id=tok.hospital_id,
            event_type="token.waiting",
            from_status=TokenStatus.CHECKED_IN.value,
            to_status=TokenStatus.WAITING.value,
            actor_user_id=ctx.user_id,
        )
    )
    db.add(
        AuditLog(
            hospital_id=tok.hospital_id,
            actor_user_id=ctx.user_id,
            action="queue.token_checked_in",
            resource_type="queue_token",
            resource_id=str(tok.id),
            details={"from_status": prev, "to_status": TokenStatus.WAITING.value},
        )
    )
    waiting = await _recompute_waiting_estimates(db, tok.hospital_id, dept)
    pos = next((i + 1 for i, t in enumerate(waiting) if t.id == tok.id), 1)
    await db.commit()
    await _broadcast_queue_event(tok.hospital_id, tok.department_id, "token_checked_in", {"token_id": str(tok.id)})
    is_demo = bool(getattr(hospital, "is_demo", False) or (hospital.raw_tags or {}).get("is_demo", False))
    return _serialize_token(
        tok,
        position=pos,
        patients_ahead=pos - 1,
        department_name=dept.name,
        hospital_name=hospital.name,
        hospital_address=hospital.address_text,
        is_demo=is_demo,
    )


@router.get("/api/v1/queues/departments/{department_id}")
async def list_department_queue(
    department_id: uuid.UUID,
    ctx: AuthContext = Depends(
        require_roles(RoleName.DOCTOR.value, RoleName.RECEPTIONIST.value, RoleName.HOSPITAL_ADMIN.value, RoleName.SUPER_ADMIN.value)
    ),
    db: AsyncSession = Depends(get_db),
):
    dept = (await db.execute(select(Department).where(Department.id == department_id))).scalar_one_or_none()
    if dept is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found.")
    enforce_hospital_tenant(ctx, dept.hospital_id)

    rows = (
        await db.execute(
            select(QueueToken, Patient.full_name, Patient.patient_code)
            .join(Patient, QueueToken.patient_id == Patient.id)
            .where(
                QueueToken.department_id == department_id,
                QueueToken.status.in_([TokenStatus.WAITING.value, TokenStatus.CALLED.value, TokenStatus.IN_CONSULTATION.value]),
            )
            .order_by(desc(QueueToken.priority_rank), asc(QueueToken.sequence_number))
        )
    ).all()
    return {
        "department_id": str(department_id),
        "department_name": dept.name,
        "tokens": [
            {
                **_serialize_token(tok, department_name=dept.name),
                "patient_name": p_name,
                "patient_code": p_code,
            }
            for tok, p_name, p_code in rows
        ],
    }


@router.post("/api/v1/queues/departments/{department_id}/call-next")
async def call_next_patient(
    department_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(RoleName.DOCTOR.value, RoleName.RECEPTIONIST.value, RoleName.HOSPITAL_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    dept = (await db.execute(select(Department).where(Department.id == department_id))).scalar_one_or_none()
    if dept is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found.")
    enforce_hospital_tenant(ctx, dept.hospital_id)

    doctor = None
    if ctx.role == RoleName.DOCTOR.value:
        doctor = (await db.execute(select(Doctor).where(Doctor.user_id == ctx.user_id))).scalar_one_or_none()

    stmt = (
        select(QueueToken)
        .where(
            QueueToken.hospital_id == dept.hospital_id,
            QueueToken.department_id == department_id,
            QueueToken.status == TokenStatus.WAITING.value,
        )
        .order_by(desc(QueueToken.priority_rank), asc(QueueToken.sequence_number))
        .limit(1)
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)

    next_token = (await db.execute(stmt)).scalar_one_or_none()
    if next_token is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No waiting patients in this department queue.")

    now = datetime.now(timezone.utc)
    next_token.status = TokenStatus.CALLED.value
    next_token.called_at = now
    if doctor is not None:
        next_token.doctor_id = doctor.id

    db.add(
        QueueEvent(
            token_id=next_token.id,
            hospital_id=dept.hospital_id,
            event_type="token.called",
            from_status=TokenStatus.WAITING.value,
            to_status=TokenStatus.CALLED.value,
            actor_user_id=ctx.user_id,
        )
    )

    patient = (await db.execute(select(Patient).where(Patient.id == next_token.patient_id))).scalar_one()
    if patient.user_id:
        await create_and_send_notification(
            db,
            user_id=patient.user_id,
            hospital_id=dept.hospital_id,
            token_id=next_token.id,
            title=f"Token {next_token.token_number} is now CALLED",
            body=f"Please proceed to {dept.name} consultation room.",
        )

    await _recompute_waiting_estimates(db, dept.hospital_id, dept)
    await db.commit()
    await _broadcast_queue_event(
        dept.hospital_id,
        department_id,
        "token_called",
        {"token_id": str(next_token.id), "token_number": next_token.token_number},
    )
    return _serialize_token(next_token, department_name=dept.name)


@router.post("/api/v1/queues/tokens/{token_id}/start")
async def start_consultation(
    token_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(RoleName.DOCTOR.value, RoleName.HOSPITAL_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    tok = (await db.execute(select(QueueToken).where(QueueToken.id == token_id))).scalar_one_or_none()
    if tok is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found.")
    enforce_hospital_tenant(ctx, tok.hospital_id)
    if tok.status not in {TokenStatus.CALLED.value, TokenStatus.WAITING.value}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Cannot start consultation from status {tok.status}.")

    doctor = (await db.execute(select(Doctor).where(Doctor.user_id == ctx.user_id))).scalar_one_or_none()
    doctor_id = doctor.id if doctor else tok.doctor_id
    if doctor_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Doctor assignment required to start consultation.")

    now = datetime.now(timezone.utc)
    prev = tok.status
    tok.status = TokenStatus.IN_CONSULTATION.value
    tok.started_at = now
    tok.doctor_id = doctor_id
    if doctor is not None:
        doctor.availability_status = DoctorAvailabilityStatus.IN_CONSULTATION.value

    db.add(
        Consultation(
            token_id=tok.id,
            hospital_id=tok.hospital_id,
            department_id=tok.department_id,
            doctor_id=doctor_id,
            patient_id=tok.patient_id,
            started_at=now,
        )
    )
    db.add(
        QueueEvent(
            token_id=tok.id,
            hospital_id=tok.hospital_id,
            event_type="consultation.started",
            from_status=prev,
            to_status=TokenStatus.IN_CONSULTATION.value,
            actor_user_id=ctx.user_id,
        )
    )
    # Record actual wait for ML model improvement
    pred_rec = (await db.execute(select(PredictionRecord).where(PredictionRecord.token_id == tok.id))).scalar_one_or_none()
    if pred_rec is not None:
        # Normalize created_at: SQLite returns naive UTC datetimes; make timezone-aware before subtraction
        created_at = tok.created_at
        if created_at is not None and created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        if created_at is not None:
            pred_rec.actual_wait_minutes = round(max(0.0, (now - created_at).total_seconds() / 60.0), 2)

    await db.commit()
    await _broadcast_queue_event(tok.hospital_id, tok.department_id, "consultation_started", {"token_id": str(tok.id)})
    return _serialize_token(tok)


@router.post("/api/v1/queues/tokens/{token_id}/complete")
async def complete_consultation(
    token_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(RoleName.DOCTOR.value, RoleName.HOSPITAL_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    tok = (await db.execute(select(QueueToken).where(QueueToken.id == token_id))).scalar_one_or_none()
    if tok is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found.")
    enforce_hospital_tenant(ctx, tok.hospital_id)
    if tok.status != TokenStatus.IN_CONSULTATION.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Token is {tok.status}, not IN_CONSULTATION.")

    now = datetime.now(timezone.utc)
    tok.status = TokenStatus.COMPLETED.value
    tok.completed_at = now

    consult = (await db.execute(select(Consultation).where(Consultation.token_id == tok.id))).scalar_one_or_none()
    if consult is not None:
        consult.ended_at = now
        started = consult.started_at
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        consult.duration_minutes = round(max(1.0, (now - started).total_seconds() / 60.0), 2)

    doctor = (await db.execute(select(Doctor).where(Doctor.user_id == ctx.user_id))).scalar_one_or_none()
    if doctor is not None:
        doctor.availability_status = DoctorAvailabilityStatus.AVAILABLE.value

    dept = (await db.execute(select(Department).where(Department.id == tok.department_id))).scalar_one()
    await _recompute_waiting_estimates(db, tok.hospital_id, dept)
    db.add(
        QueueEvent(
            token_id=tok.id,
            hospital_id=tok.hospital_id,
            event_type="consultation.completed",
            from_status=TokenStatus.IN_CONSULTATION.value,
            to_status=TokenStatus.COMPLETED.value,
            actor_user_id=ctx.user_id,
        )
    )
    await db.commit()
    await _broadcast_queue_event(tok.hospital_id, tok.department_id, "consultation_completed", {"token_id": str(tok.id)})
    return _serialize_token(tok)


@router.post("/api/v1/queues/tokens/{token_id}/cancel")
async def cancel_token(
    token_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(
            select(QueueToken, Patient, Hospital)
            .join(Patient, QueueToken.patient_id == Patient.id)
            .join(Hospital, QueueToken.hospital_id == Hospital.id)
            .where(QueueToken.id == token_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found.")
    tok, patient, hospital = row

    if ctx.role == RoleName.PATIENT.value:
        if patient.user_id != ctx.user_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot cancel another patient's token.")
        if not (hospital.queue_policies or {}).get("allow_patient_cancel", True):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hospital policy does not allow self-cancellation.")
        if tok.status not in {TokenStatus.BOOKED.value, TokenStatus.CHECKED_IN.value, TokenStatus.WAITING.value}:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only BOOKED, CHECKED_IN, or WAITING tokens can be cancelled by patients.")
    else:
        enforce_hospital_tenant(ctx, tok.hospital_id)

    if tok.status in {TokenStatus.COMPLETED.value, TokenStatus.CANCELLED.value}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Token already {tok.status}.")

    prev = tok.status
    tok.status = TokenStatus.CANCELLED.value
    tok.cancelled_at = datetime.now(timezone.utc)
    dept = (await db.execute(select(Department).where(Department.id == tok.department_id))).scalar_one()
    await _recompute_waiting_estimates(db, tok.hospital_id, dept)
    db.add(
        QueueEvent(
            token_id=tok.id,
            hospital_id=tok.hospital_id,
            event_type="token.cancelled",
            from_status=prev,
            to_status=TokenStatus.CANCELLED.value,
            actor_user_id=ctx.user_id,
        )
    )
    db.add(
        AuditLog(
            hospital_id=tok.hospital_id,
            actor_user_id=ctx.user_id,
            action="queue.token_cancelled",
            resource_type="queue_token",
            resource_id=str(tok.id),
            details={"from_status": prev, "to_status": TokenStatus.CANCELLED.value},
        )
    )
    await db.commit()
    await _broadcast_queue_event(tok.hospital_id, tok.department_id, "token_cancelled", {"token_id": str(tok.id)})
    is_demo = bool(getattr(hospital, "is_demo", False) or (hospital.raw_tags or {}).get("is_demo", False))
    return _serialize_token(tok, department_name=dept.name, hospital_name=hospital.name, hospital_address=hospital.address_text, is_demo=is_demo)


@router.post("/api/v1/queues/demo/advance/{token_id}")
async def demo_advance_token(
    token_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """DEMO MODE ONLY: simulate queue progression for a demo token so patients can observe live status updates."""
    if not is_demo_simulation_enabled():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Demo progression is disabled outside demo/development mode.")

    row = (
        await db.execute(
            select(QueueToken, Patient, Department, Hospital)
            .join(Patient, QueueToken.patient_id == Patient.id)
            .join(Department, QueueToken.department_id == Department.id)
            .join(Hospital, QueueToken.hospital_id == Hospital.id)
            .where(QueueToken.id == token_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found.")
    tok, patient, dept, hospital = row
    is_demo = bool(getattr(hospital, "is_demo", False) or (hospital.raw_tags or {}).get("is_demo", False))
    if not is_demo:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Demo progression only applies to demo facilities.")
    if ctx.role == RoleName.PATIENT.value and patient.user_id != ctx.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot advance another patient's token.")

    transitions = {
        TokenStatus.BOOKED.value: TokenStatus.CHECKED_IN.value,
        TokenStatus.CHECKED_IN.value: TokenStatus.WAITING.value,
        TokenStatus.WAITING.value: TokenStatus.CALLED.value,
        TokenStatus.CALLED.value: TokenStatus.IN_CONSULTATION.value,
        TokenStatus.IN_CONSULTATION.value: TokenStatus.COMPLETED.value,
    }
    next_status = transitions.get(tok.status)
    if next_status is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Token in {tok.status} cannot advance further.")

    now = datetime.now(timezone.utc)
    prev = tok.status
    tok.status = next_status
    if next_status == TokenStatus.CHECKED_IN.value:
        tok.checked_in_at = now
    elif next_status == TokenStatus.CALLED.value:
        tok.called_at = now
    elif next_status == TokenStatus.IN_CONSULTATION.value:
        tok.started_at = now
    elif next_status == TokenStatus.COMPLETED.value:
        tok.completed_at = now

    db.add(
        QueueEvent(
            token_id=tok.id,
            hospital_id=tok.hospital_id,
            event_type="demo.token_advanced",
            from_status=prev,
            to_status=next_status,
            actor_user_id=ctx.user_id,
            event_metadata={"simulated": True},
        )
    )
    if patient.user_id:
        await create_and_send_notification(
            db,
            user_id=patient.user_id,
            hospital_id=tok.hospital_id,
            token_id=tok.id,
            title=f"[DEMO] Token {tok.token_number}: {next_status}",
            body=f"Simulated queue update for {dept.name} at {hospital.name}.",
        )
    await _recompute_waiting_estimates(db, tok.hospital_id, dept)
    await db.commit()
    await _broadcast_queue_event(tok.hospital_id, tok.department_id, "demo_token_advanced", {"token_id": str(tok.id), "status": next_status})
    return _serialize_token(
        tok,
        department_name=dept.name,
        hospital_name=hospital.name,
        hospital_address=hospital.address_text,
        is_demo=True,
    )


@router.post("/api/v1/queues/tokens/{token_id}/no-show")
async def mark_no_show(
    token_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(RoleName.RECEPTIONIST.value, RoleName.DOCTOR.value, RoleName.HOSPITAL_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    tok = (await db.execute(select(QueueToken).where(QueueToken.id == token_id))).scalar_one_or_none()
    if tok is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found.")
    enforce_hospital_tenant(ctx, tok.hospital_id)
    prev = tok.status
    tok.status = TokenStatus.NO_SHOW.value
    dept = (await db.execute(select(Department).where(Department.id == tok.department_id))).scalar_one()
    await _recompute_waiting_estimates(db, tok.hospital_id, dept)
    db.add(
        AuditLog(
            hospital_id=tok.hospital_id,
            actor_user_id=ctx.user_id,
            action="queue.mark_no_show",
            resource_type="queue_token",
            resource_id=str(tok.id),
        )
    )
    db.add(
        QueueEvent(
            token_id=tok.id,
            hospital_id=tok.hospital_id,
            event_type="token.no_show",
            from_status=prev,
            to_status=TokenStatus.NO_SHOW.value,
            actor_user_id=ctx.user_id,
        )
    )
    await db.commit()
    await _broadcast_queue_event(tok.hospital_id, tok.department_id, "token_no_show", {"token_id": str(tok.id)})
    return _serialize_token(tok)


@router.post("/api/v1/queues/tokens/{token_id}/emergency-override")
async def emergency_priority_override(
    token_id: uuid.UUID,
    payload: EmergencyOverrideRequest,
    ctx: AuthContext = Depends(require_roles(RoleName.RECEPTIONIST.value, RoleName.HOSPITAL_ADMIN.value, RoleName.SUPER_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    """Staff-only emergency priority insertion with mandatory reason and immutable audit logging."""
    tok_stmt = select(QueueToken).where(QueueToken.id == token_id)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        tok_stmt = tok_stmt.with_for_update()
    tok = (await db.execute(tok_stmt)).scalar_one_or_none()
    if tok is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found.")
    enforce_hospital_tenant(ctx, tok.hospital_id)
    if tok.status != TokenStatus.WAITING.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only WAITING tokens can receive emergency priority.")

    waiting_before = (
        await db.execute(
            select(QueueToken.id)
            .where(
                QueueToken.hospital_id == tok.hospital_id,
                QueueToken.department_id == tok.department_id,
                QueueToken.status == TokenStatus.WAITING.value,
            )
            .order_by(desc(QueueToken.priority_rank), asc(QueueToken.sequence_number))
        )
    ).scalars().all()
    prev_pos = waiting_before.index(tok.id) + 1 if tok.id in waiting_before else 1

    tok.priority_level = PriorityLevel.EMERGENCY.value
    tok.priority_rank = 100
    await db.flush()

    dept = (await db.execute(select(Department).where(Department.id == tok.department_id))).scalar_one()
    waiting_after = await _recompute_waiting_estimates(db, tok.hospital_id, dept)
    new_pos = next((i + 1 for i, t in enumerate(waiting_after) if t.id == tok.id), 1)

    db.add(
        EmergencyOverride(
            token_id=tok.id,
            hospital_id=tok.hospital_id,
            department_id=tok.department_id,
            staff_user_id=ctx.user_id,
            reason=payload.reason.strip(),
            previous_position=prev_pos,
            new_position=new_pos,
        )
    )
    db.add(
        AuditLog(
            hospital_id=tok.hospital_id,
            actor_user_id=ctx.user_id,
            action="queue.emergency_override",
            resource_type="queue_token",
            resource_id=str(tok.id),
            reason=payload.reason.strip(),
            details={"previous_position": prev_pos, "new_position": new_pos},
        )
    )
    db.add(
        QueueEvent(
            token_id=tok.id,
            hospital_id=tok.hospital_id,
            event_type="queue.emergency_override",
            from_status=tok.status,
            to_status=tok.status,
            actor_user_id=ctx.user_id,
            event_metadata={"reason": payload.reason.strip(), "new_position": new_pos},
        )
    )
    await db.commit()
    await _broadcast_queue_event(
        tok.hospital_id,
        tok.department_id,
        "emergency_override",
        {"token_id": str(tok.id), "token_number": tok.token_number, "new_position": new_pos},
    )
    return _serialize_token(tok, position=new_pos, patients_ahead=new_pos - 1, department_name=dept.name)


@router.post("/api/v1/queues/tokens/{token_id}/correct")
async def correct_token_status(
    token_id: uuid.UUID,
    payload: StaffCorrectionRequest,
    ctx: AuthContext = Depends(require_roles(RoleName.RECEPTIONIST.value, RoleName.HOSPITAL_ADMIN.value, RoleName.SUPER_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    tok = (await db.execute(select(QueueToken).where(QueueToken.id == token_id))).scalar_one_or_none()
    if tok is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found.")
    enforce_hospital_tenant(ctx, tok.hospital_id)
    prev = tok.status
    tok.status = payload.status
    dept = (await db.execute(select(Department).where(Department.id == tok.department_id))).scalar_one()
    await _recompute_waiting_estimates(db, tok.hospital_id, dept)
    db.add(
        AuditLog(
            hospital_id=tok.hospital_id,
            actor_user_id=ctx.user_id,
            action="queue.staff_correction",
            resource_type="queue_token",
            resource_id=str(tok.id),
            reason=payload.reason.strip(),
            details={"from_status": prev, "to_status": payload.status},
        )
    )
    await db.commit()
    await _broadcast_queue_event(tok.hospital_id, tok.department_id, "token_corrected", {"token_id": str(tok.id)})
    return _serialize_token(tok)


@router.get("/api/v1/queues/public/{hospital_id}")
async def public_waiting_room_display(hospital_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Privacy-safe public display: token numbers & status ONLY, zero patient PII."""
    hospital = (await db.execute(select(Hospital).where(Hospital.id == hospital_id))).scalar_one_or_none()
    if hospital is None or hospital.onboarding_state != OnboardingState.ONBOARDED.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Live queue is not available at this hospital yet.")

    rows = (
        await db.execute(
            select(QueueToken.token_number, QueueToken.status, Department.name, Department.name_ta, Department.code, QueueToken.updated_at)
            .join(Department, QueueToken.department_id == Department.id)
            .where(
                QueueToken.hospital_id == hospital_id,
                QueueToken.status.in_([TokenStatus.CALLED.value, TokenStatus.IN_CONSULTATION.value, TokenStatus.WAITING.value]),
            )
            .order_by(desc(QueueToken.priority_rank), asc(QueueToken.sequence_number))
            .limit(40)
        )
    ).all()

    return {
        "hospital_id": str(hospital_id),
        "hospital_name": hospital.name,
        "now_serving": [
            {
                "token_number": r[0],
                "status": r[1],
                "department_name": r[2],
                "department_name_ta": r[3],
                "department_code": r[4],
                "updated_at": r[5].isoformat(),
            }
            for r in rows
            if r[1] in {TokenStatus.CALLED.value, TokenStatus.IN_CONSULTATION.value}
        ],
        "up_next": [
            {
                "token_number": r[0],
                "status": r[1],
                "department_name": r[2],
                "department_name_ta": r[3],
                "department_code": r[4],
            }
            for r in rows
            if r[1] == TokenStatus.WAITING.value
        ][:12],
    }


@router.websocket("/api/v1/ws/queues/{hospital_id}")
async def queue_updates_ws(
    websocket: WebSocket,
    hospital_id: uuid.UUID,
    department_id: uuid.UUID | None = Query(default=None),
):
    await websocket.accept()
    WS_ACTIVE_CONNECTIONS.labels("queue-service").inc()
    redis = await get_redis()
    pubsub = redis.pubsub()
    await pubsub.subscribe(_ws_channel(hospital_id))
    try:
        await websocket.send_json({"event": "connected", "hospital_id": str(hospital_id)})
        while True:
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if msg and msg.get("data"):
                raw = msg["data"]
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8")
                data = json.loads(raw)
                if department_id is None or data.get("department_id") == str(department_id):
                    await websocket.send_json(data)
            try:
                # Non-blocking check for client ping/close
                await asyncio.wait_for(websocket.receive_text(), timeout=0.05)
            except asyncio.TimeoutError:
                pass
    except WebSocketDisconnect:
        pass
    finally:
        WS_ACTIVE_CONNECTIONS.labels("queue-service").dec()
        await pubsub.close()
