from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.cache import cache_aside
from shared.database import get_db
from shared.models import (
    Consultation,
    Department,
    Doctor,
    DoctorAvailabilityStatus,
    EtlRun,
    Hospital,
    HospitalJoinRequest,
    OnboardingState,
    QueueToken,
    RoleName,
    TokenStatus,
)
from shared.security import AuthContext, enforce_hospital_tenant, require_roles

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.get("/hospitals/{hospital_id}/summary")
async def hospital_analytics_summary(
    hospital_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(RoleName.SUPER_ADMIN.value, RoleName.HOSPITAL_ADMIN.value, RoleName.RECEPTIONIST.value)),
    db: AsyncSession = Depends(get_db),
):
    enforce_hospital_tenant(ctx, hospital_id)
    hospital = (await db.execute(select(Hospital).where(Hospital.id == hospital_id))).scalar_one_or_none()
    if hospital is None or hospital.onboarding_state != OnboardingState.ONBOARDED.value:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Onboarded hospital not found.")

    async def _compute():
        today = datetime.now(timezone.utc).date()
        tokens = (
            await db.execute(
                select(QueueToken).where(QueueToken.hospital_id == hospital_id, QueueToken.token_date == today)
            )
        ).scalars().all()
        depts = (
            await db.execute(
                select(Department).where(Department.hospital_id == hospital_id, Department.deleted_at.is_(None))
            )
        ).scalars().all()
        doctors = (
            await db.execute(select(Doctor).where(Doctor.hospital_id == hospital_id, Doctor.deleted_at.is_(None)))
        ).scalars().all()
        consultations = (
            await db.execute(
                select(Consultation).where(Consultation.hospital_id == hospital_id, Consultation.ended_at.is_not(None))
            )
        ).scalars().all()

        active_statuses = {TokenStatus.WAITING.value, TokenStatus.CALLED.value, TokenStatus.IN_CONSULTATION.value}
        active_count = sum(1 for t in tokens if t.status in active_statuses)
        waits = [t.estimated_wait_minutes for t in tokens if t.estimated_wait_minutes is not None]
        avg_wait = round(sum(waits) / len(waits), 1) if waits else 0.0
        durations = [c.duration_minutes for c in consultations if c.duration_minutes is not None]
        avg_consult = round(sum(durations) / len(durations), 1) if durations else 0.0
        available_docs = sum(
            1
            for d in doctors
            if d.is_available and d.availability_status in {DoctorAvailabilityStatus.AVAILABLE.value, DoctorAvailabilityStatus.IN_CONSULTATION.value}
        )

        dept_workload = []
        for dept in depts:
            dept_tokens = [t for t in tokens if t.department_id == dept.id]
            waiting_n = sum(1 for t in dept_tokens if t.status == TokenStatus.WAITING.value)
            in_prog_n = sum(1 for t in dept_tokens if t.status in {TokenStatus.CALLED.value, TokenStatus.IN_CONSULTATION.value})
            completed_n = sum(1 for t in dept_tokens if t.status == TokenStatus.COMPLETED.value)
            dept_workload.append(
                {
                    "department_id": str(dept.id),
                    "department_name": dept.name,
                    "code": dept.code,
                    "waiting": waiting_n,
                    "in_progress": in_prog_n,
                    "completed": completed_n,
                    "total_today": len(dept_tokens),
                }
            )

        hourly_counts: dict[int, int] = {}
        for t in tokens:
            hr = t.created_at.hour
            hourly_counts[hr] = hourly_counts.get(hr, 0) + 1
        peak_hours = [{"hour": f"{h:02d}:00", "tokens": hourly_counts[h]} for h in sorted(hourly_counts)]

        return {
            "hospital_id": str(hospital_id),
            "date": str(today),
            "total_patients_today": len(tokens),
            "active_queue_count": active_count,
            "completed_today": sum(1 for t in tokens if t.status == TokenStatus.COMPLETED.value),
            "average_estimated_wait_minutes": avg_wait,
            "average_consultation_minutes": avg_consult,
            "available_doctors": available_docs,
            "total_doctors": len(doctors),
            "department_workload": dept_workload,
            "peak_hours": peak_hours,
        }

    data, cache_hit = await cache_aside(f"analytics:summary:{hospital_id}", ttl_seconds=20, loader=_compute)
    return {**data, "cache_hit": cache_hit}


@router.get("/hospitals/{hospital_id}/export")
async def export_hospital_report(
    hospital_id: uuid.UUID,
    fmt: str = Query(default="csv", alias="format", pattern="^(csv|json)$"),
    ctx: AuthContext = Depends(require_roles(RoleName.SUPER_ADMIN.value, RoleName.HOSPITAL_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    enforce_hospital_tenant(ctx, hospital_id)
    rows = (
        await db.execute(
            select(QueueToken, Department.name)
            .join(Department, QueueToken.department_id == Department.id)
            .where(QueueToken.hospital_id == hospital_id)
            .order_by(desc(QueueToken.created_at))
            .limit(1000)
        )
    ).all()

    records = [
        {
            "token_number": tok.token_number,
            "department": dept_name,
            "token_date": str(tok.token_date),
            "status": tok.status,
            "priority_level": tok.priority_level,
            "estimated_wait_minutes": tok.estimated_wait_minutes,
            "created_at": tok.created_at.isoformat(),
            "completed_at": tok.completed_at.isoformat() if tok.completed_at else "",
        }
        for tok, dept_name in rows
    ]

    if fmt == "json":
        return {"hospital_id": str(hospital_id), "records": records}

    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=[
            "token_number",
            "department",
            "token_date",
            "status",
            "priority_level",
            "estimated_wait_minutes",
            "created_at",
            "completed_at",
        ],
    )
    writer.writeheader()
    writer.writerows(records)
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=carequeue-report-{hospital_id}.csv"},
    )


@router.get("/coverage")
async def chennai_coverage_dashboard(
    _ctx: AuthContext = Depends(require_roles(RoleName.SUPER_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    """Super Admin Chennai directory coverage & onboarding funnel metrics."""
    hospitals = (
        await db.execute(select(Hospital).where(Hospital.deleted_at.is_(None), Hospital.duplicate_of_id.is_(None)))
    ).scalars().all()
    join_counts_rows = (
        await db.execute(
            select(HospitalJoinRequest.hospital_id, func.count(HospitalJoinRequest.id)).group_by(HospitalJoinRequest.hospital_id)
        )
    ).all()
    join_counts = {str(hid): cnt for hid, cnt in join_counts_rows}

    total = len(hospitals)
    with_phone = sum(1 for h in hospitals if h.phone)
    onboarded = sum(1 for h in hospitals if h.onboarding_state == OnboardingState.ONBOARDED.value)
    claimed = sum(1 for h in hospitals if h.onboarding_state == OnboardingState.CLAIMED.value)
    discovered = sum(1 for h in hospitals if h.onboarding_state == OnboardingState.DISCOVERED.value)
    needs_review = sum(1 for h in hospitals if h.needs_review)

    by_locality: dict[str, dict[str, int]] = {}
    for h in hospitals:
        loc = h.locality or "Unspecified"
        bucket = by_locality.setdefault(loc, {"total": 0, "onboarded": 0, "with_phone": 0})
        bucket["total"] += 1
        if h.onboarding_state == OnboardingState.ONBOARDED.value:
            bucket["onboarded"] += 1
        if h.phone:
            bucket["with_phone"] += 1

    last_etl = (await db.execute(select(EtlRun).order_by(desc(EtlRun.started_at)).limit(1))).scalar_one_or_none()
    top_requested = sorted(
        [
            {"hospital_id": str(h.id), "name": h.name, "locality": h.locality, "requests": join_counts.get(str(h.id), 0)}
            for h in hospitals
            if join_counts.get(str(h.id), 0) > 0
        ],
        key=lambda x: x["requests"],
        reverse=True,
    )[:10]

    return {
        "total_facilities": total,
        "discovered": discovered,
        "claimed": claimed,
        "onboarded": onboarded,
        "needs_review": needs_review,
        "pct_with_phone": round((with_phone / total) * 100, 1) if total else 0.0,
        "pct_onboarded": round((onboarded / total) * 100, 1) if total else 0.0,
        "by_locality": [
            {"locality": k, **v} for k, v in sorted(by_locality.items(), key=lambda item: item[1]["total"], reverse=True)
        ],
        "top_join_requests": top_requested,
        "last_etl": (
            {
                "id": str(last_etl.id),
                "status": last_etl.status,
                "started_at": last_etl.started_at.isoformat(),
                "finished_at": last_etl.finished_at.isoformat() if last_etl.finished_at else None,
                "counts": last_etl.counts,
                "error": last_etl.error,
            }
            if last_etl
            else None
        ),
    }
