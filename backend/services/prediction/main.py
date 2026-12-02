from __future__ import annotations

from services.prediction.router import router as prediction_router
from shared.app_factory import create_service_app

app = create_service_app(service_name="prediction-service", title="CareQueue Waiting-Time Prediction Service")
app.include_router(prediction_router)
