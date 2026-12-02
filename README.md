# CareQueue

**Hospital Waiting-Time Intelligence & Queue Management Platform** — Chennai-first launch with a Slate & Terracotta design system.

## Overview

CareQueue digitizes outpatient hospital queues and provides real-time queue tracking, transparent estimated waiting times, department workload visibility, and staff-controlled emergency priority workflows.

For the Chennai launch:
- **Hospital Directory** is populated from OpenStreetMap via a scheduled Overpass API ETL (`DISCOVERED` listings).
- **Live Queues & Wait Estimates** exist strictly for verified `ONBOARDED` hospitals. `DISCOVERED` listings never fabricate wait times or tokens.
- **Privacy by Design (DPDP Act, 2023):** User coordinates for "Find care near me" are processed in-memory per request, never stored, and scrubbed from logs and traces.

## Project Structure

```text
carequeue/
├── config/regions/          # Region configurations (chennai.yaml)
├── frontend/                # React 18 + TypeScript + Vite + Tailwind + shadcn/ui + MapLibre
├── backend/
│   ├── shared/              # Shared SQLAlchemy models, RBAC, Redis, rate limit, circuit breaker, telemetry
│   ├── services/            # Modular FastAPI services (auth, patient, queue, doctor, prediction, notification, analytics)
│   ├── migrations/          # Alembic + PostGIS migrations
│   └── tests/               # Backend unit, integration, security, and resilience tests
├── ml/                      # Synthetic dataset generator, model training & evaluation, saved artifacts
├── infrastructure/
│   ├── docker/              # Service Dockerfiles
│   ├── nginx/               # Dev & Prod NGINX reverse proxy configs
│   ├── kong/                # Declarative Kong API Gateway configuration
│   ├── kubernetes/          # Production Kubernetes manifests
│   ├── helm/carequeue/      # Helm chart (standard & lite VM values)
│   ├── monitoring/          # Prometheus, Grafana dashboards, OpenTelemetry collector
│   └── scripts/             # Secrets generation, backup/restore, smoke tests
├── tests/load/              # Locust / k6 load testing suites
├── .github/workflows/       # PR CI & Build/Deploy CD pipelines
└── docs/                    # Architecture, API, DB schema, security, infra, Chennai launch docs
```

## Quick Start (Docker Compose)

1. Copy `.env.example` to `.env` and run `./infrastructure/scripts/gen-secrets.sh` (or set values manually).
2. Start all services:
   ```bash
   docker compose up --build
   ```
3. Run database migrations and optional Chennai OSM import / test hospital seed:
   ```bash
   docker compose exec queue-service alembic upgrade head
   ```

See [docs/architecture.md](docs/architecture.md), [docs/deployment.md](docs/deployment.md), and [docs/roadmap.md](docs/roadmap.md) for full details.
