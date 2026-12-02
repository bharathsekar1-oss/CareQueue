from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.database import get_db
from shared.models import (
    Appointment,
    AuditLog,
    Department,
    Doctor,
    Hospital,
    OnboardingState,
    Patient,
    QueueToken,
    RoleName,
    TokenStatus,
    User,
)
from shared.security import AuthContext, enforce_hospital_tenant, get_current_user, require_roles

router = APIRouter(prefix="/api/v1/patients", tags=["patients"])


class WalkInCreateRequest(BaseModel):
    hospital_id: uuid.UUID
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    preferred_language: str = Field(default="en", pattern="^(en|ta)$")


class AppointmentCreateRequest(BaseModel):
    hospital_id: uuid.UUID
    department_id: uuid.UUID
    scheduled_for: datetime


@router.get("/me")
async def get_my_patient_profile(
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    patient = (await db.execute(select(Patient).where(Patient.user_id == ctx.user_id))).scalar_one_or_none()
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient profile not found.")
    return {
        "id": str(patient.id),
        "patient_code": patient.patient_code,
        "full_name": patient.full_name,
        "phone": patient.phone,
        "preferred_language": patient.preferred_language,
    }


@router.get("/me/visits")
async def get_my_visits(
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    patient = (await db.execute(select(Patient).where(Patient.user_id == ctx.user_id))).scalar_one_or_none()
    if patient is None:
        return {"visits": []}

    stmt = (
        select(QueueToken, Hospital, Department.name)
        .join(Hospital, QueueToken.hospital_id == Hospital.id)
        .join(Department, QueueToken.department_id == Department.id)
        .where(QueueToken.patient_id == patient.id)
        .order_by(desc(QueueToken.created_at))
        .limit(50)
    )
    rows = (await db.execute(stmt)).all()

    doc_ids = [tok.doctor_id for tok, _, _ in rows if tok.doctor_id]
    doc_names: dict[uuid.UUID, str] = {}
    if doc_ids:
        doc_rows = (
            await db.execute(
                select(Doctor.id, User.full_name).join(User, Doctor.user_id == User.id).where(Doctor.id.in_(doc_ids))
            )
        ).all()
        doc_names = {did: name for did, name in doc_rows}

    visits = []
    for tok, hosp, d_name in rows:
        pos = None
        ahead = None
        if tok.status in {TokenStatus.WAITING.value, TokenStatus.CHECKED_IN.value}:
            waiting_ids = (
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
            if tok.id in waiting_ids:
                idx = waiting_ids.index(tok.id)
                pos = idx + 1
                ahead = idx
            elif tok.status == TokenStatus.CHECKED_IN.value:
                pos = len(waiting_ids) + 1
                ahead = len(waiting_ids)

        is_demo = bool(getattr(hosp, "is_demo", False) or (hosp.raw_tags or {}).get("is_demo", False))
        visits.append(
            {
                "token_id": str(tok.id),
                "token_number": tok.token_number,
                "hospital_id": str(tok.hospital_id),
                "hospital_name": hosp.name,
                "hospital_address": hosp.address_text,
                "department_id": str(tok.department_id),
                "department_name": d_name,
                "doctor_id": str(tok.doctor_id) if tok.doctor_id else None,
                "doctor_name": doc_names.get(tok.doctor_id) if tok.doctor_id else None,
                "status": tok.status,
                "token_date": str(tok.token_date),
                "queue_position": pos,
                "patients_ahead": ahead,
                "estimated_wait_minutes": tok.estimated_wait_minutes,
                "is_demo": is_demo,
                "can_cancel": tok.status in {TokenStatus.BOOKED.value, TokenStatus.CHECKED_IN.value, TokenStatus.WAITING.value},
                "created_at": tok.created_at.isoformat(),
                "completed_at": tok.completed_at.isoformat() if tok.completed_at else None,
            }
        )

    return {"visits": visits}


@router.post("/walk-in", status_code=status.HTTP_201_CREATED)
async def register_walk_in_patient(
    payload: WalkInCreateRequest,
    ctx: AuthContext = Depends(require_roles(RoleName.RECEPTIONIST.value, RoleName.HOSPITAL_ADMIN.value, RoleName.SUPER_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    enforce_hospital_tenant(ctx, payload.hospital_id)
    hospital = (await db.execute(select(Hospital).where(Hospital.id == payload.hospital_id))).scalar_one_or_none()
    if hospital is None or hospital.onboarding_state != OnboardingState.ONBOARDED.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hospital is not onboarded for walk-in registration.")

    patient_id = uuid.uuid4()
    patient = Patient(
        id=patient_id,
        hospital_id=payload.hospital_id,
        patient_code=f"WLK-{str(patient_id)[:8].upper()}",
        full_name=payload.full_name.strip(),
        phone=payload.phone,
        preferred_language=payload.preferred_language,
    )
    db.add(patient)
    db.add(
        AuditLog(
            hospital_id=payload.hospital_id,
            actor_user_id=ctx.user_id,
            action="patient.walk_in_create",
            resource_type="patient",
            resource_id=str(patient.id),
        )
    )
    await db.commit()
    return {
        "id": str(patient.id),
        "patient_code": patient.patient_code,
        "full_name": patient.full_name,
        "hospital_id": str(patient.hospital_id),
    }


@router.post("/appointments", status_code=status.HTTP_201_CREATED)
async def book_appointment(
    payload: AppointmentCreateRequest,
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    patient = (await db.execute(select(Patient).where(Patient.user_id == ctx.user_id))).scalar_one_or_none()
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient profile required.")
    hospital = (await db.execute(select(Hospital).where(Hospital.id == payload.hospital_id))).scalar_one_or_none()
    if hospital is None or hospital.onboarding_state != OnboardingState.ONBOARDED.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Appointments are available only for onboarded hospitals.")

    appt = Appointment(
        hospital_id=payload.hospital_id,
        department_id=payload.department_id,
        patient_id=patient.id,
        scheduled_for=payload.scheduled_for,
        status="SCHEDULED",
        visit_reference=f"VIS-{str(uuid.uuid4())[:8].upper()}",
    )
    db.add(appt)
    await db.commit()
    return {
        "id": str(appt.id),
        "visit_reference": appt.visit_reference,
        "scheduled_for": appt.scheduled_for.isoformat(),
        "status": appt.status,
    }


@router.get("/appointments")
async def list_my_appointments(
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    patient = (await db.execute(select(Patient).where(Patient.user_id == ctx.user_id))).scalar_one_or_none()
    if patient is None:
        return {"appointments": []}
    rows = (
        await db.execute(
            select(Appointment).where(Appointment.patient_id == patient.id).order_by(desc(Appointment.scheduled_for))
        )
    ).scalars().all()
    return {
        "appointments": [
            {
                "id": str(a.id),
                "hospital_id": str(a.hospital_id),
                "department_id": str(a.department_id),
                "visit_reference": a.visit_reference,
                "scheduled_for": a.scheduled_for.isoformat(),
                "status": a.status,
            }
            for a in rows
        ]
    }
