

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.bootstrap import bootstrap_system
from shared.config import get_settings
from shared.database import get_db
from shared.models import (
    AuditLog,
    Department,
    Doctor,
    DoctorAvailabilityStatus,
    DoctorDepartment,
    Hospital,
    Notification,
    OnboardingState,
    Patient,
    QueueToken,
    Role,
    RoleName,
    User,
)
from shared.rate_limiter import RateLimitDependency, client_ip_from_request
from shared.redis_client import get_redis
from shared.security import (
    AuthContext,
    create_access_token,
    create_refresh_token,
    decode_token,
    enforce_hospital_tenant,
    ensure_roles_seeded,
    get_current_user,
    hash_ip,
    hash_password,
    require_roles,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

EmailField = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)


class RegisterRequest(BaseModel):
    email: str = EmailField
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    preferred_language: str = Field(default="en", pattern="^(en|ta)$")
    home_locality: str | None = Field(default=None, max_length=120)
    consent_accepted: bool


class LoginRequest(BaseModel):
    email: str = EmailField
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str


class StaffCreateRequest(BaseModel):
    email: str = EmailField
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    role: str = Field(pattern="^(hospital_admin|doctor|receptionist)$")
    hospital_id: uuid.UUID
    department_id: uuid.UUID | None = None
    specialization: str = Field(default="General Medicine", max_length=160)
    registration_number: str | None = Field(default=None, max_length=64)
    preferred_language: str = Field(default="en", pattern="^(en|ta)$")


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    preferred_language: str | None = Field(default=None, pattern="^(en|ta)$")
    home_locality: str | None = Field(default=None, max_length=120)


def _token_response(user: User, role_name: str) -> dict:
    access = create_access_token(user_id=user.id, role=role_name, hospital_id=user.hospital_id)
    refresh, _ = create_refresh_token(user_id=user.id)
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "user": {
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "role": role_name,
            "hospital_id": str(user.hospital_id) if user.hospital_id else None,
            "preferred_language": user.preferred_language,
            "home_locality": user.home_locality,
        },
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register_patient(
    payload: RegisterRequest,
    request: Request,
    _rl=Depends(RateLimitDependency(scope="register", limit=20, window_seconds=60)),
    db: AsyncSession = Depends(get_db),
):
    if not payload.consent_accepted:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Privacy notice consent is required to register.",
        )

    roles = await ensure_roles_seeded(db)
    existing = (await db.execute(select(User).where(User.email == payload.email.lower()))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")

    now = datetime.now(timezone.utc)
    user = User(
        email=payload.email.lower(),
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role_id=roles[RoleName.PATIENT.value].id,
        hospital_id=None,
        preferred_language=payload.preferred_language,
        home_locality=payload.home_locality,
        consent_accepted_at=now,
        is_active=True,
    )
    db.add(user)
    await db.flush()

    patient = Patient(
        user_id=user.id,
        patient_code=f"PAT-{str(user.id)[:8].upper()}",
        full_name=user.full_name,
        phone=user.phone,
        preferred_language=user.preferred_language,
    )
    db.add(patient)
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="user.register",
            resource_type="user",
            resource_id=str(user.id),
            ip_hash=hash_ip(client_ip_from_request(request)),
            details={"role": RoleName.PATIENT.value},
        )
    )
    await db.commit()
    return _token_response(user, RoleName.PATIENT.value)


@router.post("/login")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    _rl=Depends(RateLimitDependency(scope="login", window_seconds=60)),
    db: AsyncSession = Depends(get_db),
):
    await bootstrap_system(db)
    redis = await get_redis()
    email_key = payload.email.lower()
    lock_key = f"login_fail:{email_key}"
    fail_count_raw = await redis.get(lock_key)
    if fail_count_raw and int(fail_count_raw) >= 10:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Account temporarily locked due to repeated failed login attempts. Try again in 15 minutes.",
            headers={"Retry-After": "900"},
        )

    stmt = (
        select(User, Role)
        .join(Role, User.role_id == Role.id)
        .where(User.email == email_key, User.deleted_at.is_(None))
    )
    row = (await db.execute(stmt)).first()
    if row is None or not verify_password(payload.password, row[0].password_hash):
        fails = await redis.incr(lock_key)
        if fails == 1:
            await redis.expire(lock_key, 900)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    user, role = row
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated.")

    await redis.delete(lock_key)
    db.add(
        AuditLog(
            hospital_id=user.hospital_id,
            actor_user_id=user.id,
            action="user.login",
            resource_type="user",
            resource_id=str(user.id),
            ip_hash=hash_ip(client_ip_from_request(request)),
            details={"role": role.name},
        )
    )
    await db.commit()
    return _token_response(user, role.name)


@router.post("/refresh")
async def refresh_tokens(payload: RefreshRequest, db: AsyncSession = Depends(get_db)):
    data = decode_token(payload.refresh_token)
    if data.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")

    jti = str(data.get("jti", ""))
    redis = await get_redis()
    if jti and await redis.get(f"revoked_jti:{jti}"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token already revoked.")

    user_id = uuid.UUID(data["sub"])
    row = (
        await db.execute(
            select(User, Role)
            .join(Role, User.role_id == Role.id)
            .where(User.id == user_id, User.deleted_at.is_(None), User.is_active.is_(True))
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found.")

    if jti:
        settings = get_settings()
        await redis.set(f"revoked_jti:{jti}", "1", ex=settings.jwt_refresh_token_expire_days * 86400)
    return _token_response(row[0], row[1].name)


@router.post("/logout")
async def logout(
    ctx: AuthContext = Depends(get_current_user),
    refresh_token: str | None = None,
):
    redis = await get_redis()
    settings = get_settings()
    if ctx.jti:
        await redis.set(f"revoked_jti:{ctx.jti}", "1", ex=settings.jwt_access_token_expire_minutes * 60)
    if refresh_token:
        try:
            data = decode_token(refresh_token)
            r_jti = data.get("jti")
            if r_jti:
                await redis.set(f"revoked_jti:{r_jti}", "1", ex=settings.jwt_refresh_token_expire_days * 86400)
        except HTTPException:
            pass
    return {"status": "logged_out"}


@router.get("/me")
async def get_me(ctx: AuthContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    user = (await db.execute(select(User).where(User.id == ctx.user_id))).scalar_one()
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "phone": user.phone,
        "role": ctx.role,
        "hospital_id": str(user.hospital_id) if user.hospital_id else None,
        "preferred_language": user.preferred_language,
        "home_locality": user.home_locality,
        "permissions": sorted(ctx.permissions),
    }


@router.patch("/me")
async def update_me(
    payload: ProfileUpdateRequest,
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user = (await db.execute(select(User).where(User.id == ctx.user_id))).scalar_one()
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.preferred_language is not None:
        user.preferred_language = payload.preferred_language
    if payload.home_locality is not None:
        user.home_locality = payload.home_locality
    await db.commit()
    return {"status": "updated", "preferred_language": user.preferred_language, "home_locality": user.home_locality}


@router.get("/me/export")
async def export_my_data(ctx: AuthContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """DPDP Act 2023 personal data export."""
    user = (await db.execute(select(User).where(User.id == ctx.user_id))).scalar_one()
    patient = (await db.execute(select(Patient).where(Patient.user_id == ctx.user_id))).scalar_one_or_none()
    tokens = []
    if patient is not None:
        rows = (await db.execute(select(QueueToken).where(QueueToken.patient_id == patient.id))).scalars().all()
        tokens = [
            {
                "token_number": t.token_number,
                "status": t.status,
                "token_date": str(t.token_date),
                "created_at": t.created_at.isoformat(),
            }
            for t in rows
        ]
    notifs = (await db.execute(select(Notification).where(Notification.user_id == ctx.user_id))).scalars().all()
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "user": {
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "phone": user.phone,
            "preferred_language": user.preferred_language,
            "home_locality": user.home_locality,
            "consent_accepted_at": user.consent_accepted_at.isoformat() if user.consent_accepted_at else None,
        },
        "visits": tokens,
        "notifications": [{"title": n.title, "body": n.body, "created_at": n.created_at.isoformat()} for n in notifs],
    }


@router.delete("/me")
async def delete_my_account(
    request: Request,
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """DPDP Act 2023 account deletion & PII anonymization."""
    user = (await db.execute(select(User).where(User.id == ctx.user_id))).scalar_one()
    now = datetime.now(timezone.utc)
    anon_suffix = str(user.id)[:8]
    user.email = f"deleted-{anon_suffix}@anonymized.invalid"
    user.full_name = "Deleted User"
    user.phone = None
    user.home_locality = None
    user.is_active = False
    user.deleted_at = now

    patient = (await db.execute(select(Patient).where(Patient.user_id == ctx.user_id))).scalar_one_or_none()
    if patient is not None:
        patient.full_name = "Deleted Patient"
        patient.phone = None
        patient.deleted_at = now

    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="user.dpdp_delete",
            resource_type="user",
            resource_id=str(user.id),
            ip_hash=hash_ip(client_ip_from_request(request)),
        )
    )
    await db.commit()
    redis = await get_redis()
    if ctx.jti:
        await redis.set(f"revoked_jti:{ctx.jti}", "1", ex=3600)
    return {"status": "deleted"}


@router.post("/staff", status_code=status.HTTP_201_CREATED)
async def create_staff_account(
    payload: StaffCreateRequest,
    ctx: AuthContext = Depends(require_roles(RoleName.SUPER_ADMIN.value, RoleName.HOSPITAL_ADMIN.value)),
    db: AsyncSession = Depends(get_db),
):
    enforce_hospital_tenant(ctx, payload.hospital_id)
    if payload.role == RoleName.HOSPITAL_ADMIN.value and ctx.role != RoleName.SUPER_ADMIN.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only Super Admin can create Hospital Admins.")

    hospital = (await db.execute(select(Hospital).where(Hospital.id == payload.hospital_id))).scalar_one_or_none()
    if hospital is None or hospital.onboarding_state != OnboardingState.ONBOARDED.value:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Hospital must be ONBOARDED before adding staff.")

    roles = await ensure_roles_seeded(db)
    existing = (await db.execute(select(User).where(User.email == payload.email.lower()))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered.")

    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role_id=roles[payload.role].id,
        hospital_id=payload.hospital_id,
        preferred_language=payload.preferred_language,
        consent_accepted_at=datetime.now(timezone.utc),
        is_active=True,
    )
    db.add(user)
    await db.flush()

    doctor_id = None
    if payload.role == RoleName.DOCTOR.value:
        doctor = Doctor(
            user_id=user.id,
            hospital_id=payload.hospital_id,
            registration_number=payload.registration_number,
            specialization=payload.specialization,
            is_available=True,
            availability_status=DoctorAvailabilityStatus.AVAILABLE.value,
        )
        db.add(doctor)
        await db.flush()
        doctor_id = str(doctor.id)
        if payload.department_id:
            dept = (
                await db.execute(
                    select(Department).where(
                        Department.id == payload.department_id,
                        Department.hospital_id == payload.hospital_id,
                    )
                )
            ).scalar_one_or_none()
            if dept is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found in hospital.")
            db.add(DoctorDepartment(doctor_id=doctor.id, department_id=dept.id, is_primary=True))

    db.add(
        AuditLog(
            hospital_id=payload.hospital_id,
            actor_user_id=ctx.user_id,
            action="staff.create",
            resource_type="user",
            resource_id=str(user.id),
            details={"role": payload.role},
        )
    )
    await db.commit()
    return {"id": str(user.id), "email": user.email, "role": payload.role, "doctor_id": doctor_id}
