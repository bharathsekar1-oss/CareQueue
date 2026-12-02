# CareQueue API Specification (v1)

All REST APIs are versioned under `/api/v1` and routed through Kong API Gateway.
Every response includes `X-Request-ID` (correlation ID). Rate-limited endpoints return `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`, and `Retry-After` on HTTP `429`.

## 1. Auth Service (`/api/v1/auth`)
- `POST /api/v1/auth/register` — Patient registration (requires consent flag; Argon2id password hash; returns user + tokens).
- `POST /api/v1/auth/login` — Email + password login; brute-force protected (`5/min` per IP+email); returns JWT access + refresh tokens.
- `POST /api/v1/auth/refresh` — Rotate refresh token.
- `POST /api/v1/auth/logout` — Revoke current refresh token / session in Redis.
- `GET /api/v1/auth/me` — Current authenticated user profile & permissions.
- `GET /api/v1/auth/me/export` — DPDP Act data export (JSON of user profile, visits, notifications).
- `DELETE /api/v1/auth/me` — DPDP Act account soft-deletion and PII anonymization.

## 2. Discovery, Hospitals & Doctor/Department Service (`/api/v1/hospitals`, `/api/v1/doctors`)
- `GET /api/v1/hospitals/nearby?lat=&lon=&radius_km=10&type=&onboarded=&locality=&pincode=&operator_type=`
  - Public endpoint (IP rate-limited). Uses PostGIS `ST_DWithin` + `ST_Distance`.
  - **Privacy:** `lat` and `lon` are validated and immediately scrubbed from access logs and telemetry.
- `GET /api/v1/hospitals/localities` — Returns imported `locality` & `pincode` options from PostgreSQL (zero external API call).
- `GET /api/v1/hospitals/search?q=` — Explicit-submit Nominatim proxy (global 1 req/s Redis rate limit + long-TTL cache, no autocomplete).
- `GET /api/v1/hospitals/{hospital_id}` — Hospital detail. Returns departments & live wait estimates **only** if `onboarding_state == ONBOARDED`.
- `POST /api/v1/hospitals/{hospital_id}/join-request` — Rate-limited endpoint for patients to ask a `DISCOVERED` hospital to join CareQueue.
- `POST /api/v1/hospitals/{hospital_id}/claim` — Authenticated hospital representative submits onboarding claim (`DISCOVERED` → `CLAIMED`).
- `POST /api/v1/admin/hospitals/{hospital_id}/approve` — Super Admin approves claim (`CLAIMED` → `ONBOARDED`).
- `POST /api/v1/admin/etl/run` — Super Admin triggers Overpass ETL manually; `GET /api/v1/admin/etl/runs` lists ETL runs & coverage stats.
- `GET /api/v1/hospitals/{hospital_id}/departments` — Cached via Redis (`cache-aside`).
- `POST /api/v1/hospitals/{hospital_id}/departments` — Hospital Admin manages departments & operating hours.
- `PATCH /api/v1/doctors/me/availability` — Doctor updates availability (`AVAILABLE`, `ON_BREAK`, `UNAVAILABLE`) with reason; invalidates cache & triggers queue estimate recalculation.

## 3. Queue Management Service (`/api/v1/queues`, `/ws/queues`)
- `POST /api/v1/queues/tokens` — Generate digital token for `ONBOARDED` hospital + department. Rejects `DISCOVERED`/`CLAIMED` hospitals with HTTP `403`. Rejects patient-supplied emergency flags.
- `POST /api/v1/queues/walk-in` — Receptionist registers walk-in patient and generates token.
- `GET /api/v1/queues/tokens/{token_id}` — Patient/staff view of token status, position, patients ahead, estimated wait range (`is_estimate: true`), and `last_updated_at`.
- `POST /api/v1/queues/tokens/{token_id}/cancel` — Patient (own token, while `WAITING`) or staff cancels token.
- `POST /api/v1/queues/departments/{department_id}/call-next` — Doctor/Staff atomically calls next eligible token (`SELECT ... FOR UPDATE SKIP LOCKED` / priority order).
- `POST /api/v1/queues/tokens/{token_id}/start` — Doctor starts consultation (`CALLED` → `IN_CONSULTATION`).
- `POST /api/v1/queues/tokens/{token_id}/complete` — Doctor completes consultation (`IN_CONSULTATION` → `COMPLETED`), records duration for ML & analytics.
- `POST /api/v1/queues/tokens/{token_id}/no-show` — Staff marks `NO_SHOW` (with audit log).
- `POST /api/v1/queues/tokens/{token_id}/emergency-override` — **Receptionist / Hospital Admin only** (`403` for Patients/Doctors). Requires non-empty `reason`; records `emergency_overrides` + `audit_logs` + broadcasts live queue update.
- `GET /api/v1/queues/public/{hospital_id}` — Non-identifying public waiting-room display (`token_number`, `department_code`, `status`, `updated_at` — **zero patient PII**). Rejects non-onboarded hospitals.
- `WS /api/v1/ws/queues/{hospital_id}?department_id=...` — Live WebSocket feed backed by Redis Pub/Sub across replicas.

## 4. Prediction Service (`/api/v1/predictions`)
- `POST /api/v1/predictions/estimate` — Internal/authenticated endpoint returning `estimated_wait_minutes`, `wait_min`, `wait_max`, `method` (`ml` | `baseline`), `confidence_label`, `is_estimate: true`, `disclaimer`.
- `GET /api/v1/predictions/leave-at?token_id=&travel_minutes=` — Computes suggested departure window for an active token at an onboarded hospital.

## 5. Notification & Analytics Services
- `GET /api/v1/notifications` — Authenticated user notifications; `POST /api/v1/notifications/push-subscribe` registers VAPID Web Push subscription.
- `GET /api/v1/analytics/hospitals/{hospital_id}/summary` — KPIs, department workload, hourly peaks, doctor workload (cached).
- `GET /api/v1/analytics/hospitals/{hospital_id}/export?format=csv` — Export queue performance report.
- `GET /api/v1/analytics/coverage` — Super Admin Chennai directory coverage metrics.
