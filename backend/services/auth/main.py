from __future__ import annotations

from services.auth.router import router as auth_router
from shared.app_factory import create_service_app

app = create_service_app(service_name="auth-service", title="CareQueue Auth Service")
app.include_router(auth_router)
