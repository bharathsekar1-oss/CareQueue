# CareQueue System Architecture

## 1. Architectural Principles

CareQueue uses a **modular microservices architecture** backed by PostgreSQL (with PostGIS), Redis, NGINX, and Kong API Gateway. It is designed to run both in a multi-replica Kubernetes cluster and in a cost-free single-VM profile (`k3s` lite values or `docker compose`).

### Key Boundaries
1. **NGINX (Reverse Proxy & TLS Edge)** terminates HTTPS, serves the static React/PWA build, handles WebSocket upgrades, enforces connection/body limits, and routes `/api/*` and `/ws/*` to Kong (or directly to services in dev).
2. **Kong API Gateway** acts as the single API entry point: service-level routing, gateway-level IP rate limiting, request-size limits, correlation ID injection (`X-Request-ID`), and structured API logging.
3. **Backend Services (FastAPI)** validate JWTs and enforce fine-grained RBAC + tenant isolation (`hospital_id`) at the service layer, while Redis provides user-based rate limiting, cache-aside caching, Pub/Sub for cross-replica WebSocket broadcasting, and Streams for asynchronous notifications/analytics events.

> **Why both NGINX and Kong?** See [docs/infrastructure.md](infrastructure.md#reverse-proxy-vs-api-gateway) for the explicit separation of responsibilities without duplicating auth/rate-limiting logic unnecessarily.

---

## 2. Logical Services

```mermaid
flowchart LR
    Client["Patient / Staff Browser & PWA"] --> NGINX["NGINX Reverse Proxy (TLS, Static SPA, WS Upgrade)"]
    NGINX --> Kong["Kong API Gateway (Single Entry Point, Routing, Req Limits)"]

    Kong --> Auth["Auth Service :8001"]
    Kong --> Patient["Patient Service :8002"]
    Kong --> Queue["Queue Service :8003 (+ WebSockets)"]
    Kong --> Doctor["Doctor & Dept Service :8004"]
    Kong --> Prediction["Prediction Service :8005"]
    Kong --> Notification["Notification Service :8006"]
    Kong --> Analytics["Analytics Service :8007"]

    Queue -- "Circuit Breaker (HTTP)" --> Prediction
    Queue -- "Redis Streams" --> Notification
    Queue -- "Redis Pub/Sub" --> Queue
    Doctor -- "HTTP / Events" --> Queue

    Auth --> PG[("PostgreSQL 16 + PostGIS")]
    Patient --> PG
    Queue --> PG
    Doctor --> PG
    Prediction --> PG
    Analytics --> PG
    Notification --> PG

    Auth --> Redis[("Redis 7")]
    Queue --> Redis
    Doctor --> Redis
    Prediction --> Redis
    Notification --> Redis
    Analytics --> Redis
```

### Service Responsibilities

| Service | Port | Core Responsibilities |
|---|---|---|
| **Auth Service** | `8001` | Registration, login/logout, Argon2id password hashing, JWT access/refresh tokens, RBAC roles/permissions, session management, DPDP account export/delete. |
| **Patient Service** | `8002` | Patient profiles (minimal PII), medical visit references, appointment metadata, visit history, consent recording. |
| **Queue Service** | `8003` | Digital token generation (atomic PG transactions), queue assignment, state machine (`WAITING`→`CALLED`→`IN_CONSULTATION`→`COMPLETED`/`CANCELLED`/`NO_SHOW`), check-in, emergency priority overrides with audit logs, WebSocket live updates via Redis Pub/Sub, Redis-backed rate limiting. |
| **Doctor & Dept Service** | `8004` | Multi-tenant hospitals, onboarding states (`DISCOVERED`/`CLAIMED`/`ONBOARDED`), PostGIS nearby discovery, Overpass ETL runner, hospital join requests, departments, operating hours, doctor availability & consultation status, cache-aside Redis caching. |
| **Prediction Service** | `8005` | Mathematical baseline estimator + Scikit-learn ML inference (`LinearRegression`, `RandomForest`, `GradientBoosting` via Joblib), uncertainty interval calculation, fallback handling, "Leave at" helper computation. |
| **Notification Service** | `8006` | Consumes queue events from Redis Streams, sends Web Push (VAPID), Email (Resend/Brevo/SMTP/mock), in-app notifications, configurable disabled-by-default SMS (TRAI DLT documented). |
| **Analytics Service** | `8007` | Department workload, average wait times, peak hours, doctor workload, daily stats, CSV/JSON report export, Chennai OSM ETL coverage dashboard. |

---

## 3. Concurrency, Consistency & Real-Time Guarantees

- **Token Generation & Queue Transitions:** Wrapped in PostgreSQL `SERIALIZABLE` / `SELECT ... FOR UPDATE` row locks on department queue counters so duplicate tokens, double-calling by two doctors, and race conditions during emergency insertion are impossible.
- **Cross-Replica WebSocket Fan-out:** Every queue mutation commits to PostgreSQL first, then publishes a structured event to Redis Pub/Sub (`carequeue:ws:hospital:{id}:dept:{id}`). All `queue-service` replicas subscribe and push to their connected WebSocket clients.
- **Caching Safety:** Redis caches hospital/department metadata, doctor availability, and public statistics using cache-aside with TTLs and explicit invalidation on mutation. Critical state transitions always read authoritative state from PostgreSQL.
- **Resilience:** Inter-service HTTP calls (e.g., `queue-service` → `prediction-service`, `doctor-service` → `external_clients`) pass through a `CircuitBreaker` (`CLOSED` → `OPEN` → `HALF_OPEN`) with timeouts and explicit fallback behavior. Critical queue mutations never fake success on downstream failure.

---

## 4. Service Discovery

- **Docker Compose:** Docker embedded DNS resolves service names (`auth-service`, `queue-service`, etc.).
- **Kubernetes / k3s:** ClusterIP Services expose stable Kubernetes DNS names (`auth-service.carequeue.svc.cluster.local`, short name `auth-service` inside the `carequeue` namespace). EndpointSlices update dynamically as HPA adds or removes pods. No IPs are hardcoded anywhere in code or configuration.
