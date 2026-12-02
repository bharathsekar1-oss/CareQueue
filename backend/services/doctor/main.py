from __future__ import annotations

from services.doctor.router import router as doctor_router
from shared.app_factory import create_service_app

app = create_service_app(service_name="doctor-service", title="CareQueue Doctor, Department & Discovery Service")
app.include_router(doctor_router)
