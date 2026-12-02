from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.config import get_settings
from shared.database import get_db
from shared.models import Notification, RoleName
from shared.redis_client import get_redis
from shared.security import AuthContext, get_current_user, require_roles

logger = logging.getLogger("carequeue.notification")
router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])

STREAM_KEY = "carequeue:events:notifications"


class NotificationDispatchRequest(BaseModel):
    user_id: uuid.UUID
    hospital_id: uuid.UUID | None = None
    token_id: uuid.UUID | None = None
    channel: str = Field(default="in_app", pattern="^(in_app|email|web_push|sms)$")
    title: str = Field(min_length=1, max_length=255)
    body: str = Field(min_length=1, max_length=2000)
    recipient_email: str | None = None


async def deliver_email(recipient_email: str, subject: str, body: str) -> str:
    """Configurable free-tier email delivery (mock in dev; Resend/Brevo when keys supplied)."""
    settings = get_settings()
    provider = settings.notification_email_provider.lower()
    if provider == "mock":
        logger.info("Mock email sent", extra={"extra_fields": {"subject": subject, "provider": "mock"}})
        return "SENT"
    if provider == "resend" and settings.resend_api_key:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {settings.resend_api_key}"},
                json={"from": settings.email_from, "to": [recipient_email], "subject": subject, "text": body},
            )
            return "SENT" if resp.is_success else "FAILED"
    if provider == "brevo" and settings.brevo_api_key:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={"api-key": settings.brevo_api_key},
                json={
                    "sender": {"email": settings.email_from},
                    "to": [{"email": recipient_email}],
                    "subject": subject,
                    "textContent": body,
                },
            )
            return "SENT" if resp.is_success else "FAILED"
    return "SKIPPED_UNCONFIGURED"


async def publish_notification_event(payload: dict[str, Any]) -> None:
    redis = await get_redis()
    await redis.xadd(STREAM_KEY, {k: str(v) for k, v in payload.items() if v is not None}, maxlen=10000)


async def create_and_send_notification(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    hospital_id: uuid.UUID | None,
    token_id: uuid.UUID | None,
    title: str,
    body: str,
    channel: str = "in_app",
    recipient_email: str | None = None,
) -> Notification:
    settings = get_settings()
    delivery_status = "SENT"
    if channel == "sms" and not settings.sms_enabled:
        delivery_status = "SKIPPED_DISABLED"
    elif channel == "email" and recipient_email:
        delivery_status = await deliver_email(recipient_email, title, body)

    notif = Notification(
        user_id=user_id,
        hospital_id=hospital_id,
        token_id=token_id,
        channel=channel,
        title=title,
        body=body,
        status=delivery_status,
        sent_at=datetime.now(timezone.utc) if delivery_status == "SENT" else None,
    )
    db.add(notif)
    await publish_notification_event(
        {
            "user_id": str(user_id),
            "hospital_id": str(hospital_id) if hospital_id else "",
            "token_id": str(token_id) if token_id else "",
            "channel": channel,
            "status": delivery_status,
            "title": title,
        }
    )
    return notif


@router.get("")
async def list_my_notifications(
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(Notification)
            .where(Notification.user_id == ctx.user_id)
            .order_by(desc(Notification.created_at))
            .limit(50)
        )
    ).scalars().all()
    return {
        "notifications": [
            {
                "id": str(n.id),
                "channel": n.channel,
                "title": n.title,
                "body": n.body,
                "status": n.status,
                "token_id": str(n.token_id) if n.token_id else None,
                "created_at": n.created_at.isoformat(),
            }
            for n in rows
        ]
    }


@router.patch("/{notification_id}/read")
async def mark_notification_read(
    notification_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    notif = (
        await db.execute(
            select(Notification).where(Notification.id == notification_id, Notification.user_id == ctx.user_id)
        )
    ).scalar_one_or_none()
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    notif.status = "READ"
    await db.commit()
    return {"id": str(notif.id), "status": notif.status}


@router.post("/dispatch", status_code=status.HTTP_201_CREATED)
async def dispatch_notification(
    payload: NotificationDispatchRequest,
    _ctx: AuthContext = Depends(
        require_roles(RoleName.SUPER_ADMIN.value, RoleName.HOSPITAL_ADMIN.value, RoleName.RECEPTIONIST.value)
    ),
    db: AsyncSession = Depends(get_db),
):
    notif = await create_and_send_notification(
        db,
        user_id=payload.user_id,
        hospital_id=payload.hospital_id,
        token_id=payload.token_id,
        title=payload.title,
        body=payload.body,
        channel=payload.channel,
        recipient_email=payload.recipient_email,
    )
    await db.commit()
    return {"id": str(notif.id), "status": notif.status}
