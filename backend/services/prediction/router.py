from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from services.prediction.estimator import PredictionInput, get_estimator
from shared.database import get_db
from shared.models import Hospital, OnboardingState, QueueToken

router = APIRouter(prefix="/api/v1/predictions", tags=["predictions"])


class EstimateRequest(BaseModel):
    hospital_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    patients_ahead: int = Field(ge=0, le=500)
    available_doctors: int = Field(ge=0, le=50)
    avg_consultation_minutes: float = Field(gt=0, le=120, default=12.0)
    historical_avg_minutes: float | None = Field(default=None, gt=0, le=120)
    emergency_ahead: int = Field(default=0, ge=0, le=50)
    department_workload_ratio: float | None = Field(default=None, ge=0.0, le=20.0)
    hour_of_day: int | None = Field(default=None, ge=0, le=23)
    doctors_on_break: int = Field(default=0, ge=0, le=20)
    has_historical_data: bool = False


@router.post("/estimate")
async def estimate_wait_time(payload: EstimateRequest):
    estimator = get_estimator()
    inp = PredictionInput(
        patients_ahead=payload.patients_ahead,
        available_doctors=payload.available_doctors,
        avg_consultation_minutes=payload.avg_consultation_minutes,
        historical_avg_minutes=payload.historical_avg_minutes,
        emergency_ahead=payload.emergency_ahead,
        department_workload_ratio=payload.department_workload_ratio,
        hour_of_day=payload.hour_of_day,
        doctors_on_break=payload.doctors_on_break,
        has_historical_data=payload.has_historical_data,
    )
    return estimator.predict(inp)


@router.get("/leave-at")
async def compute_leave_at(
    token_id: uuid.UUID,
    travel_minutes: float = Query(default=20.0, ge=0.0, le=180.0),
    buffer_minutes: float = Query(default=10.0, ge=0.0, le=60.0),
    db: AsyncSession = Depends(get_db),
):
    """Leave-at helper strictly for onboarded hospitals."""
    row = (
        await db.execute(
            select(QueueToken, Hospital)
            .join(Hospital, QueueToken.hospital_id == Hospital.id)
            .where(QueueToken.id == token_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found.")
    token, hospital = row
    if hospital.onboarding_state != OnboardingState.ONBOARDED.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Live wait time and departure guidance are only available for onboarded hospitals.",
        )

    wait_min = token.estimated_wait_min if token.estimated_wait_min is not None else (token.estimated_wait_minutes or 0.0)
    wait_max = token.estimated_wait_max if token.estimated_wait_max is not None else (token.estimated_wait_minutes or 0.0)
    now = datetime.now(timezone.utc)
    # Conservative departure uses wait_min minus travel and arrival buffer
    offset_minutes = max(0.0, wait_min - travel_minutes - buffer_minutes)
    leave_at = now + timedelta(minutes=offset_minutes)
    return {
        "token_id": str(token.id),
        "wait_min": round(wait_min, 1),
        "wait_max": round(wait_max, 1),
        "travel_minutes": travel_minutes,
        "buffer_minutes": buffer_minutes,
        "recommended_leave_at": leave_at.isoformat(),
        "leave_in_minutes": round(offset_minutes, 1),
        "is_estimate": True,
        "note": f"Estimated wait ≈ {round(wait_min)}–{round(wait_max)} min. Leave in ~{round(offset_minutes)} min if travel takes ≈ {round(travel_minutes)} min.",
    }
