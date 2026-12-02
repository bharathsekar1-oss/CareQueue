from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = Field(default="development")
    demo_mode: bool = Field(default=False)
    inprocess_services: bool = Field(default=False)
    log_level: str = Field(default="INFO")
    app_name: str = Field(default="CareQueue")
    service_name: str = Field(default="carequeue-service")

    region_config_path: str = Field(default=str(Path(__file__).resolve().parents[2] / "config" / "regions" / "chennai.yaml"))
    default_region_id: str = Field(default="chennai")

    # Database
    database_url: str = Field(default="postgresql+asyncpg://carequeue_app:carequeue_dev@postgres:5432/carequeue")
    database_sync_url: str = Field(default="postgresql+psycopg://carequeue_app:carequeue_dev@postgres:5432/carequeue")
    db_pool_size: int = Field(default=10)
    db_max_overflow: int = Field(default=20)

    # Redis
    redis_url: str = Field(default="redis://redis:6379/0")

    # JWT
    jwt_secret_key: str = Field(default="dev-only-change-in-production-at-least-32-chars")
    jwt_algorithm: str = Field(default="HS256")
    jwt_access_token_expire_minutes: int = Field(default=30)
    jwt_refresh_token_expire_days: int = Field(default=7)

    # Bootstrap Super Admin
    bootstrap_super_admin_email: str = Field(default="admin@carequeue.local")
    bootstrap_super_admin_password: str = Field(default="")
    bootstrap_super_admin_name: str = Field(default="CareQueue Super Admin")

    # Service Discovery URLs
    auth_service_url: str = Field(default="http://auth-service:8001")
    patient_service_url: str = Field(default="http://patient-service:8002")
    queue_service_url: str = Field(default="http://queue-service:8003")
    doctor_service_url: str = Field(default="http://doctor-service:8004")
    prediction_service_url: str = Field(default="http://prediction-service:8005")
    notification_service_url: str = Field(default="http://notification-service:8006")
    analytics_service_url: str = Field(default="http://analytics-service:8007")

    # Rate Limiting
    rate_limit_public_per_minute: int = Field(default=60)
    rate_limit_auth_user_per_minute: int = Field(default=120)
    rate_limit_login_per_minute: int = Field(default=5)
    rate_limit_join_request_per_hour: int = Field(default=5)

    # Circuit Breaker
    circuit_breaker_failure_threshold: int = Field(default=5)
    circuit_breaker_recovery_timeout_seconds: int = Field(default=30)
    http_client_timeout_seconds: float = Field(default=3.0)

    # Google Maps Platform
    # server-side key (never sent to browser) – for Places API (New) calls
    google_maps_api_key: str = Field(default="")
    # browser-restricted key – sent to frontend for Maps JavaScript API only
    google_maps_browser_api_key: str = Field(default="")
    # TTL for caching Google Places results in Redis (seconds)
    google_places_cache_ttl_seconds: int = Field(default=300)

    # External APIs
    osm_contact_email: str = Field(default="ops@example.org")
    overpass_api_url: str = Field(default="https://overpass-api.de/api/interpreter")
    nominatim_api_url: str = Field(default="https://nominatim.openstreetmap.org/search")
    osrm_api_url: str = Field(default="")
    osrm_enabled: bool = Field(default=False)

    # Notifications
    notification_email_provider: str = Field(default="mock")
    resend_api_key: str = Field(default="")
    brevo_api_key: str = Field(default="")
    email_from: str = Field(default="no-reply@carequeue.local")
    vapid_public_key: str = Field(default="")
    vapid_private_key: str = Field(default="")
    vapid_subject: str = Field(default="mailto:ops@example.org")
    sms_enabled: bool = Field(default=False)

    # Security / CORS
    cors_origins: str = Field(default="http://localhost:5173,http://localhost:8080,http://localhost")
    allowed_ws_origins: str = Field(default="http://localhost:5173,http://localhost:8080,http://localhost")

    # Observability
    otel_enabled: bool = Field(default=False)
    otel_exporter_otlp_endpoint: str = Field(default="http://otel-collector:4317")

    # ML Model path
    prediction_model_path: str = Field(default=str(Path(__file__).resolve().parents[2] / "ml" / "models" / "wait_time_model.joblib"))

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_ws_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_ws_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


@lru_cache(maxsize=4)
def load_region_config(path: str | None = None) -> dict[str, Any]:
    cfg_path = Path(path or get_settings().region_config_path)
    if not cfg_path.exists():
        return {
            "region_id": "chennai",
            "display_name": "Chennai",
            "display_name_ta": "சென்னை",
            "bbox": {"south": 12.80, "west": 80.00, "north": 13.30, "east": 80.36},
            "default_center": {"lat": 13.0827, "lon": 80.2707},
            "default_zoom": 12,
            "max_search_radius_km": 25,
            "languages": ["en", "ta"],
            "emergency_numbers": ["108", "112"],
            "etl": {"overpass_timeout_seconds": 120, "consecutive_misses_before_hide": 3},
        }
    with cfg_path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)
