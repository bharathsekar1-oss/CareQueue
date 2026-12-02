import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.config import get_settings
from shared.database import get_db
from shared.models import Permission, Role, RoleName, RolePermission, User
from shared.redis_client import get_redis

_ph = PasswordHasher()
_bearer = HTTPBearer(auto_error=False)

ROLE_PERMISSIONS: dict[str, list[str]] = {
    RoleName.SUPER_ADMIN.value: [
        "hospital:manage_all",
        "hospital:approve",
        "etl:run",
        "analytics:coverage",
        "queue:view",
        "queue:manage",
        "queue:override_emergency",
        "audit:view",
    ],
    RoleName.HOSPITAL_ADMIN.value: [
        "hospital:manage_own",
        "department:manage",
        "staff:manage",
        "queue:view",
        "queue:manage",
        "queue:override_emergency",
        "analytics:view",
        "audit:view",
    ],
    RoleName.DOCTOR.value: [
        "queue:view",
        "queue:call_next",
        "consultation:manage",
        "doctor:availability",
    ],
    RoleName.RECEPTIONIST.value: [
        "patient:walkin",
        "queue:view",
        "queue:manage",
        "queue:checkin",
        "queue:override_emergency",
    ],
    RoleName.PATIENT.value: [
        "queue:view_own",
        "queue:create_own",
        "queue:cancel_own",
        "patient:self",
    ],
}


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def hash_ip(ip_address: str) -> str:
    salt = get_settings().jwt_secret_key[:16]
    return hashlib.sha256(f"{salt}:{ip_address}".encode("utf-8")).hexdigest()


def create_access_token(
    *,
    user_id: uuid.UUID,
    role: str,
    hospital_id: uuid.UUID | None,
    jti: str | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "hospital_id": str(hospital_id) if hospital_id else None,
        "type": "access",
        "jti": jti or str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_access_token_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def create_refresh_token(*, user_id: uuid.UUID, jti: str | None = None) -> tuple[str, str]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    token_jti = jti or str(uuid.uuid4())
    payload = {
        "sub": str(user_id),
        "type": "refresh",
        "jti": token_jti,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=settings.jwt_refresh_token_expire_days)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm), token_jti


def decode_token(token: str) -> dict:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token") from exc


@dataclass
class AuthContext:
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    hospital_id: uuid.UUID | None
    preferred_language: str
    permissions: set[str]
    jti: str


async def ensure_roles_seeded(db: AsyncSession) -> dict[str, Role]:
    roles: dict[str, Role] = {}
    existing_roles = (await db.execute(select(Role))).scalars().all()
    by_name = {r.name: r for r in existing_roles}
    existing_perms = {p.code: p for p in (await db.execute(select(Permission))).scalars().all()}

    for role_name, perm_codes in ROLE_PERMISSIONS.items():
        role = by_name.get(role_name)
        if role is None:
            role = Role(name=role_name, description=f"{role_name} role")
            db.add(role)
            await db.flush()
        roles[role_name] = role
        for code in perm_codes:
            perm = existing_perms.get(code)
            if perm is None:
                perm = Permission(code=code, description=code)
                db.add(perm)
                await db.flush()
                existing_perms[code] = perm
            link = (
                await db.execute(
                    select(RolePermission).where(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_id == perm.id,
                    )
                )
            ).scalar_one_or_none()
            if link is None:
                db.add(RolePermission(role_id=role.id, permission_id=perm.id))
    await db.commit()
    return roles


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> AuthContext:
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    payload = decode_token(credentials.credentials)
    if payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token")

    jti = str(payload.get("jti", ""))
    redis = await get_redis()
    if jti and await redis.get(f"revoked_jti:{jti}"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked")

    user_id = uuid.UUID(payload["sub"])
    stmt = select(User, Role).join(Role, User.role_id == Role.id).where(User.id == user_id, User.deleted_at.is_(None))
    row = (await db.execute(stmt)).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    user, role = row
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive")

    perms = set(ROLE_PERMISSIONS.get(role.name, []))
    request.state.user_id = str(user.id)
    return AuthContext(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=role.name,
        hospital_id=user.hospital_id,
        preferred_language=user.preferred_language,
        permissions=perms,
        jti=jti,
    )


async def get_optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> AuthContext | None:
    if credentials is None or not credentials.credentials:
        return None
    return await get_current_user(request, credentials, db)


def require_roles(*allowed_roles: str):
    allowed = set(allowed_roles)

    async def _checker(ctx: AuthContext = Depends(get_current_user)) -> AuthContext:
        if ctx.role not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role privileges")
        return ctx

    return _checker


def require_permissions(*required: Iterable[str]):
    needed = {str(p) for p in required}

    async def _checker(ctx: AuthContext = Depends(get_current_user)) -> AuthContext:
        if not needed.issubset(ctx.permissions):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Missing required permission")
        return ctx

    return _checker


def enforce_hospital_tenant(ctx: AuthContext, target_hospital_id: uuid.UUID) -> None:
    """Enforces multi-tenant isolation for hospital-scoped staff roles."""
    if ctx.role == RoleName.SUPER_ADMIN.value:
        return
    if ctx.role in {RoleName.HOSPITAL_ADMIN.value, RoleName.DOCTOR.value, RoleName.RECEPTIONIST.value}:
        if ctx.hospital_id != target_hospital_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-hospital access forbidden")
