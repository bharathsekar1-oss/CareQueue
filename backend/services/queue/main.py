from __future__ import annotations

from services.queue.router import router as queue_router
from shared.app_factory import create_service_app

app = create_service_app(service_name="queue-service", title="CareQueue Queue Management Service")
app.include_router(queue_router)
