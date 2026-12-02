from __future__ import annotations

import contextvars
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

correlation_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="-")

# DPDP Act 2023 privacy scrubbing: never log coordinates, passwords, tokens, or raw auth secrets.
SENSITIVE_KEYS = {
    "lat",
    "lon",
    "latitude",
    "longitude",
    "password",
    "password_hash",
    "access_token",
    "refresh_token",
    "authorization",
    "secret",
}

COORD_QUERY_RE = re.compile(r"(^|[?&])((?:lat|lon|latitude|longitude)=)[^&\s]+", re.IGNORECASE)


def scrub_query_string(value: str) -> str:
    return COORD_QUERY_RE.sub(r"\1\2[REDACTED]", value)


def scrub_dict(data: Any) -> Any:
    if isinstance(data, dict):
        cleaned: dict[str, Any] = {}
        for k, v in data.items():
            if str(k).lower() in SENSITIVE_KEYS:
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = scrub_dict(v)
        return cleaned
    if isinstance(data, list):
        return [scrub_dict(item) for item in data]
    if isinstance(data, str):
        return scrub_query_string(data)
    return data


class JsonPrivacyFormatter(logging.Formatter):
    def __init__(self, service_name: str) -> None:
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "correlation_id": correlation_id_ctx.get("-"),
            "message": scrub_query_string(record.getMessage()),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(scrub_dict(extra))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(service_name: str, level: str = "INFO") -> logging.Logger:
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(JsonPrivacyFormatter(service_name))
    root.handlers = [handler]
    return logging.getLogger(service_name)
