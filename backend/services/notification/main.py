from __future__ import annotations

from services.notification.router import router as notification_router
from shared.app_factory import create_service_app

app = create_service_app(service_name="notification-service", title="CareQueue Notification Service")
app.include_router(notification_router)
