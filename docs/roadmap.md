# CareQueue Implementation Roadmap

Combining Original Phases (1–8) and Chennai Addendum Phases (C0–C6):

| Phase | Scope | Status |
|---|---|---|
| **Phase 1** | Architecture, ER diagram, API spec, data-sources doc, roadmap, repo structure | Completed |
| **Phase 2** | Shared core (DB, PostGIS, RBAC, Redis, rate limit, circuit breaker, telemetry) + Auth, Patient, Doctor/Dept, Queue, Notification, Analytics FastAPI services + Alembic migrations | In Progress |
| **Phase 3 (incl. Phase 4 ML)** | Waiting-Time Prediction Engine (mathematical baseline + synthetic data + Linear/RF/GB ML evaluation + Joblib model + Prediction service integration) | Pending |
| **Phase 4 (Chennai C1–C3)** | `config/regions/chennai.yaml`, Overpass ETL, normalization/dedupe, PostGIS nearby API, onboarding states (`DISCOVERED`/`CLAIMED`/`ONBOARDED`), join requests, coverage stats | Pending |
| **Phase 5 (Frontend C0, C2–C4)** | React + Vite + TS + Tailwind + shadcn/ui Slate & Terracotta design system, English + Tamil i18n, MapLibre Find Care, Patient/Doctor/Reception/Admin/SuperAdmin/Public Display views, WebSocket tracker, contrast & axe tests | Pending |
| **Phase 6 (Distributed Systems)** | NGINX dev/prod reverse proxy, Kong declarative API Gateway, Redis caching & Pub/Sub multi-replica verification, circuit breaker verification | Pending |
| **Phase 7 (Infra, CI/CD, Monitoring C5)** | Multi-stage non-root Dockerfiles (amd64/arm64), `docker-compose.yml`, K8s manifests, Helm chart (standard + free-tier lite values), Prometheus, Grafana, OpenTelemetry, GitHub Actions CI/CD | Pending |
| **Phase 8 (Testing & Launch Docs C6)** | Full backend/frontend/ETL/privacy/honesty/resilience tests, Locust load test script & real run results, security & launch checklist docs | Pending |
