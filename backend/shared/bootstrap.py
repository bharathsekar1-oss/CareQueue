from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.config import get_settings
from shared.models import RoleName, User
from shared.security import ensure_roles_seeded, hash_password


async def bootstrap_system(db: AsyncSession) -> None:
    """Seeds RBAC roles/permissions and optionally creates the initial Super Admin from env.

    Never creates fabricated hospitals, patients, or queue visits in production.
    """
    roles = await ensure_roles_seeded(db)
    settings = get_settings()
    if not settings.bootstrap_super_admin_password:
        return

    existing = (
        await db.execute(select(User).where(User.email == settings.bootstrap_super_admin_email))
    ).scalar_one_or_none()
    if existing is None:
        admin = User(
            email=settings.bootstrap_super_admin_email,
            password_hash=hash_password(settings.bootstrap_super_admin_password),
            full_name=settings.bootstrap_super_admin_name,
            role_id=roles[RoleName.SUPER_ADMIN.value].id,
            hospital_id=None,
            preferred_language="en",
            consent_accepted_at=datetime.now(timezone.utc),
            is_active=True,
        )
        db.add(admin)
        await db.commit()
