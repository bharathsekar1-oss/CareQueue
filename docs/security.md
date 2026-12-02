# CareQueue – Security Architecture

## Overview

CareQueue handles sensitive healthcare data for patients in Tamil Nadu/India. This document
describes all security controls, their implementation, and the compliance posture.

---

## 1. Authentication

| Control | Implementation |
|---|---|
| **Algorithm** | JWT (HS256), access token 30 min, refresh token 7 days |
| **Password hashing** | Argon2id via `argon2-cffi` (memory=65536, time=3, parallelism=4) |
| **Brute-force protection** | Redis-backed exponential lock: 5 failed attempts → 15-min lockout |
| **Refresh token rotation** | Each refresh call issues a new refresh token and revokes the previous |
| **Token revocation** | Refresh token JTI stored in Redis; logout revokes immediately |
| **Session storage** | Stateless JWT; no server-side session table |

**Files:** `backend/shared/security.py`, `backend/services/auth/router.py`

---

## 2. Role-Based Access Control (RBAC)

Roles and their capabilities:

| Role | Key Capabilities |
|---|---|
| `PATIENT` | Generate own token; view own queue position; cancel own token |
| `DOCTOR` | View assigned department queue; call next patient; complete consultation |
| `RECEPTIONIST` | Register walk-in patients; manage queue; view all queues in hospital |
| `QUEUE_MANAGER` | All Receptionist capabilities; emergency overrides |
| `HOSPITAL_ADMIN` | All above; manage staff; configure departments |
| `SUPER_ADMIN` | All above; manage hospitals; trigger ETL |

**Emergency Priority Rule:** Emergency queue insertion is **only available to `QUEUE_MANAGER` and
above**. Patients always receive `HTTP 403`. Every emergency override writes a mandatory audit
record including: staff user ID, timestamp, reason, and affected token/queue.

The software **does not make triage decisions** and does not automatically escalate any patient
to emergency status. Human judgment by qualified hospital staff is always required.

**Files:** `backend/shared/security.py` (`ROLE_PERMISSIONS`, `require_roles`, `enforce_hospital_tenant`)

---

## 3. Multi-Tenancy & Tenant Isolation

Every API call that touches hospital-specific data calls `enforce_hospital_tenant()` which
asserts the requesting user's `hospital_id` matches the resource's `hospital_id`. Super Admins
bypass this check (audit-logged). Cross-hospital data leakage is impossible for non-super-admin
users.

---

## 4. Rate Limiting

Three layers:

1. **NGINX (edge):** Coarse IP-based limit (`limit_req_zone`) – 20 req/s general, 5 req/min auth
2. **Kong API Gateway:** Per-service rate limits (30–180 req/min depending on service)
3. **FastAPI middleware (`RateLimitDependency`):** Redis-backed sliding window per user/IP;
   authentication endpoint: 10 req/min; general: 60 req/min

Rate limit responses: `HTTP 429` with `Retry-After`, `X-RateLimit-Limit`,
`X-RateLimit-Remaining`, `X-RateLimit-Reset` headers.

**File:** `backend/shared/rate_limiter.py`

---

## 5. Data Privacy (DPDP Act 2023 Compliance)

India's Digital Personal Data Protection Act (2023) obligations:

| Requirement | Implementation |
|---|---|
| **Informed consent** | Patients tick `consent_dpdp=true` checkbox at registration; stored with timestamp |
| **Right to access** | `GET /api/v1/auth/me/export` returns all personal data as JSON |
| **Right to erasure** | `DELETE /api/v1/auth/me` anonymizes: name → "Deleted User", email → random UUID, phone → null |
| **GPS coordinates** | Processed in-memory only; **never stored, never logged**. COORD_QUERY_RE regex in logger scrubs `lat=`, `lon=` from all log lines |
| **Sensitive medical data** | CareQueue stores visit references only (department, timestamp, token number). No diagnosis, prescriptions, or clinical notes are stored |
| **Data minimization** | Only fields required for queue management are collected |

**Files:** `backend/shared/logging_utils.py` (scrubbing), `backend/services/auth/router.py` (export/delete)

---

## 6. Secure Headers

`ObservabilityMiddleware` adds the following HTTP response headers on every response:

```
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
X-XSS-Protection: 1; mode=block
Referrer-Policy: strict-origin-when-cross-origin
X-Correlation-ID: <uuid>
```

Production NGINX adds additionally:
- `Strict-Transport-Security` with 2-year max-age and preload
- `Content-Security-Policy` (strict; image-src allows OSM tiles)
- `Permissions-Policy` (geolocation self-only)

---

## 7. Transport Security

- TLS 1.2 / 1.3 only (NGINX prod config)
- HSTS with preload
- WebSocket connections over `wss://`

---

## 8. Input Validation

- Pydantic v2 strict validation on all request bodies
- UUID path parameters validated by FastAPI
- File upload endpoints: content-type and size limits enforced by Kong (`request-size-limiting`) and FastAPI
- SQL injection: impossible – all queries use SQLAlchemy ORM with parameterized queries

---

## 9. Secrets Management

| Environment | Secret handling |
|---|---|
| Local dev | `.env` file (never committed); `.env.example` with placeholders only |
| CI/CD | GitHub Actions Secrets; never printed in logs |
| Kubernetes | `Secret` objects; mounted as env vars; never in ConfigMaps |
| Production | External secret manager (e.g., AWS Secrets Manager / GCP Secret Manager) recommended |

**Files:** `.env.example`, `infrastructure/kubernetes/secrets.template.yaml`

---

## 10. Audit Logging

Emergency overrides write a `QueueEvent` record with:
- `event_type = "emergency.priority"`
- `actor_user_id` (staff member who authorized)
- `metadata.reason` (mandatory free-text)
- `metadata.previous_position` (position before override)
- Timestamp

All `QueueEvent` records are immutable (no update endpoints). They are queryable by
Hospital Admins for compliance review.

---

## 11. Dependency Security

- `pip-audit` runs in CI on every PR (`ci-pr.yml`)
- `npm audit` runs in CI on every PR
- Dependencies are pinned in `requirements.txt` and `package-lock.json`

---

## 12. Known Limitations (Local Dev)

- SQLite is used for tests only; PostgreSQL + PostGIS is used in all deployed environments
- Mock email/SMS providers used in dev (`EMAIL_PROVIDER=mock`, `SMS_ENABLED=false`)
- No real external credentials are needed to run locally

---

## Checklist

- [x] Argon2id password hashing
- [x] JWT access + refresh tokens with rotation
- [x] Brute-force lockout (Redis)
- [x] RBAC with tenant isolation
- [x] Emergency priority requires authorized staff (never patients)
- [x] Emergency overrides audit-logged
- [x] DPDP Act consent at registration
- [x] DPDP right-to-access export endpoint
- [x] DPDP right-to-erasure anonymization endpoint
- [x] GPS coordinates never stored or logged
- [x] COORD_QUERY_RE privacy scrubbing in structured logger
- [x] Secure HTTP headers
- [x] TLS in production (NGINX config)
- [x] Rate limiting at 3 layers
- [x] Input validation (Pydantic v2)
- [x] No secrets in source code
- [x] pip-audit + npm audit in CI
- [x] OSM attribution on all map/directory views (frontend)
- [x] Nominatim: explicit-submit only, global 1 req/s rate limit
