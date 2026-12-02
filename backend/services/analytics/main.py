from __future__ import annotations

from services.analytics.router import router as analytics_router
from shared.app_factory import create_service_app

app = create_service_app(service_name="analytics-service", title="CareQueue Analytics Service")
app.include_router(analytics_router)
