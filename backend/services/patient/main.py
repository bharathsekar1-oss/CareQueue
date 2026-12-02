from __future__ import annotations

from services.patient.router import router as patient_router
from shared.app_factory import create_service_app

app = create_service_app(service_name="patient-service", title="CareQueue Patient Service")
app.include_router(patient_router)
