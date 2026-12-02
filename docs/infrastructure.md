# CareQueue – Infrastructure Architecture

## NGINX vs Kong: Distinct Responsibilities

A common question: *why both NGINX and Kong?*

| Concern | NGINX | Kong |
|---|---|---|
| **TLS termination** | ✅ | ❌ |
| **Static file serving** | ✅ (SPA assets) | ❌ |
| **WebSocket upgrade** | ✅ | ✅ (passes through) |
| **Edge rate limiting** | ✅ (coarse, IP-based, `limit_req_zone`) | ❌ |
| **API-level routing** | ❌ | ✅ (service/route mapping) |
| **Per-service rate limits** | ❌ | ✅ (`rate-limiting` plugin per service) |
| **Request size limiting** | ❌ | ✅ (`request-size-limiting` plugin) |
| **API access logging** | ❌ | ✅ (`file-log` plugin → stdout) |
| **Correlation ID injection** | ❌ | ✅ (`correlation-id` plugin) |
| **Health check routing** | ❌ | ✅ |

**Traffic flow (production):**
```
Browser → NGINX (TLS + static) → Kong (API routing + plugins) → FastAPI service
```
**No duplicate auth:** JWT verification happens once, inside each FastAPI service's
`require_roles()` dependency. Kong does NOT perform JWT verification — it handles
transport-layer concerns only.

---

## Service Discovery

CareQueue uses **Kubernetes-native DNS** for all inter-service communication.

| Service Name (K8s DNS) | Port | Usage |
|---|---|---|
| `auth-service.carequeue.svc.cluster.local` | 8001 | Auth flows |
| `patient-service.carequeue.svc.cluster.local` | 8002 | Patient data |
| `queue-service.carequeue.svc.cluster.local` | 8003 | Queue management |
| `doctor-service.carequeue.svc.cluster.local` | 8004 | Doctor/dept data |
| `prediction-service.carequeue.svc.cluster.local` | 8005 | Wait estimates |
| `notification-service.carequeue.svc.cluster.local` | 8006 | Notifications |
| `analytics-service.carequeue.svc.cluster.local` | 8007 | Analytics |
| `postgres.carequeue.svc.cluster.local` | 5432 | Database |
| `redis.carequeue.svc.cluster.local` | 6379 | Cache + pub/sub |
| `kong.carequeue.svc.cluster.local` | 8000 | API gateway |

**No hardcoded IPs** anywhere. The `DATABASE_URL` and `REDIS_URL` env vars use the DNS names above.

In Docker Compose (dev), service names resolve via Docker's internal DNS (`carequeue-net` bridge network).

---

## Load Balancing

**Within Kubernetes:** Kubernetes `Service` objects distribute traffic across pod replicas using
`iptables`/`IPVS` round-robin by default. Stateless services scale horizontally via HPA.

**HPA targets:**

| Service | Min Replicas | Max Replicas | CPU Trigger |
|---|---|---|---|
| auth-service | 2 | 6 | 70% |
| queue-service | 3 | 10 | 65% |
| patient-service | 2 | 6 | 70% |
| doctor-service | 2 | 5 | 70% |
| prediction-service | 2 | 4 | 75% |

Queue service has the highest min replicas (3) because it handles WebSocket connections and
queue-critical writes. The `SELECT FOR UPDATE SKIP LOCKED` pattern ensures no token is processed
by two replicas simultaneously.

---

## Circuit Breaker

`ResilientHttpClient` wraps all external HTTP calls (Overpass, Nominatim, OSRM) with a
three-state circuit breaker:

```
CLOSED → (failure_threshold exceeded) → OPEN → (recovery_timeout elapsed) → HALF_OPEN → (success) → CLOSED
                                                                              ↓ (failure) → OPEN
```

Default thresholds: 5 failures → OPEN, 30-second recovery window.

**File:** `backend/shared/circuit_breaker.py`

---

## Redis Usage

| Use Case | Redis Data Structure | TTL |
|---|---|---|
| Rate limit counters (sliding window) | String (incr + expire) | Per-window |
| Cache: hospital info | JSON string (cache-aside) | 300s |
| Cache: doctor availability | JSON string | 60s |
| Cache: queue statistics | JSON string | 20s |
| Session revocation (refresh JTI) | String | Token expiry |
| WebSocket pub/sub (live queue) | Pub/Sub channel | N/A |
| Redis Streams (notification events) | Stream | Consumer group |
| Brute-force lockout | String (counter + TTL) | 15 min |
| Global provider rate limit (Nominatim) | String (token bucket) | 1s |

---

## Observability

**Metrics:** Every FastAPI service exposes `GET /metrics` (Prometheus format) via
`ObservabilityMiddleware`. Counters: `http_requests_total{method, path, status_code, app}`.
Histograms: `http_request_duration_seconds`. Custom: `queue_length_total`, `predicted_wait_minutes`,
`active_websocket_connections`.

**Tracing:** OpenTelemetry SDK instrumentation. `X-Correlation-ID` header propagated end-to-end.

**Logging:** Structured JSON via `logging_utils.py`. Privacy scrubbing removes coordinates.

---

## OpenStreetMap / External Data Attribution

All map views display: `© OpenStreetMap contributors` (OSM ODbL).
Nominatim calls are **explicit-submit only** (no autocomplete). A global 1 req/s Redis rate
limit (`acquire_global_provider_slot`) prevents policy violations.
Hospital directory includes `source: "OSM"` and `osm_id` for DISCOVERED listings.

**Files:** `backend/services/doctor/etl.py`, `backend/shared/external_clients.py`
