
from __future__ import annotations

import logging
import os
import time
import uuid
from pathlib import Path

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

# Ensure the Prometheus multiprocess directory exists
# BEFORE importing prometheus_client.
_prometheus_dir = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
if _prometheus_dir:
    Path(_prometheus_dir).mkdir(parents=True, exist_ok=True)

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

from shared.logging_utils import correlation_id_ctx, scrub_query_string

logger = logging.getLogger("carequeue.http")

HTTP_REQUESTS_TOTAL = Counter(
    "carequeue_http_requests_total",
    "Total HTTP requests",
    ["service", "method", "path", "status"],
)

HTTP_REQUEST_DURATION = Histogram(
    "carequeue_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["service", "method", "path"],
)

WS_ACTIVE_CONNECTIONS = Gauge(
    "carequeue_ws_active_connections",
    "Active WebSocket connections",
    ["service"],
)

QUEUE_LENGTH_GAUGE = Gauge(
    "carequeue_queue_length",
    "Current waiting queue length per department",
    ["hospital_id", "department_id"],
)

EXTERNAL_CALLS_TOTAL = Counter(
    "carequeue_external_calls_total",
    "External API calls",
    ["provider", "outcome"],
)


class ObservabilityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, service_name: str) -> None:
        super().__init__(app)
        self.service_name = service_name

    async def dispatch(self, request: Request, call_next) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = correlation_id_ctx.set(req_id)
        start = time.perf_counter()
        path = request.url.path

        scrubbed_query = (
            scrub_query_string(str(request.url.query))
            if request.url.query
            else ""
        )

        try:
            response = await call_next(request)
        except Exception:
            duration = time.perf_counter() - start

            HTTP_REQUESTS_TOTAL.labels(
                self.service_name, request.method, path, "500"
            ).inc()

            HTTP_REQUEST_DURATION.labels(
                self.service_name, request.method, path
            ).observe(duration)

            logger.exception(
                "Unhandled request exception",
                extra={
                    "extra_fields": {
                        "method": request.method,
                        "path": path,
                        "query": scrubbed_query,
                    }
                },
            )

            correlation_id_ctx.reset(token)
            raise

        duration = time.perf_counter() - start
        status_code = str(response.status_code)

        HTTP_REQUESTS_TOTAL.labels(
            self.service_name, request.method, path, status_code
        ).inc()

        HTTP_REQUEST_DURATION.labels(
            self.service_name, request.method, path
        ).observe(duration)

        response.headers["X-Request-ID"] = req_id

        for hk, hv in getattr(request.state, "rate_limit_headers", {}).items():
            response.headers[hk] = hv

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(self)"

        logger.info(
            "HTTP request completed",
            extra={
                "extra_fields": {
                    "method": request.method,
                    "path": path,
                    "query": scrubbed_query,
                    "status_code": response.status_code,
                    "duration_ms": round(duration * 1000, 2),
                }
            },
        )

        correlation_id_ctx.reset(token)
        return response


def metrics_response() -> Response:
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )
