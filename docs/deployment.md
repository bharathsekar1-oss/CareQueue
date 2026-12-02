# CareQueue – Deployment Guide

## Prerequisites

| Tool | Minimum Version | Notes |
|---|---|---|
| Docker | 24+ | With Docker Compose v2 |
| kubectl | 1.28+ | Kubernetes CLI |
| Helm | 3.14+ | Optional; chart files included |
| Python | 3.13 | Backend development and tests |
| Node.js | 22 | Frontend development and tests |

---

## Quick Start (Local Development with Docker Compose)

### 1. Clone and configure the environment

```bash
git clone https://github.com/YOUR_GITHUB_USERNAME/carequeue.git
cd carequeue
cp .env.example .env
```

Edit `.env` and configure the required values.

Minimum required `.env` values:

```env
POSTGRES_PASSWORD=CHANGE_ME_STRONG_DB_PASSWORD
REDIS_PASSWORD=CHANGE_ME_REDIS_PASSWORD
SECRET_KEY=CHANGE_ME_AT_LEAST_32_RANDOM_CHARACTERS
SUPER_ADMIN_EMAIL=admin@your-domain.com
SUPER_ADMIN_PASSWORD=CHANGE_ME_INITIAL_ADMIN_PASSWORD
```

**Security notes:**
- Generate unique, strong passwords and secret keys.
- Never commit `.env` to GitHub.
- Never use example credentials in production.
- Store production credentials in a secure secrets manager.

### 2. Start all services

```bash
docker compose up --build
```

This starts:

- PostgreSQL 16 + PostGIS
- Redis 7
- Database migrations (run-once job)
- 7 backend services
- Frontend served through NGINX
- Kong API Gateway
- NGINX reverse proxy
- Prometheus
- Grafana
- OpenTelemetry Collector

### 3. Access the application

| URL | Service |
|---|---|
| http://localhost/ | CareQueue Frontend |
| http://localhost:8000/ | Kong API Gateway |
| http://localhost:9090/ | Prometheus |
| http://localhost:3000/ | Grafana |

Use the Grafana credentials configured in your environment. Change all default credentials before production deployment.

### 4. Seed demo data

For local development and demonstration only:

```bash
docker compose exec doctor-service python -m shared.demo_seed
```

**Important:**
- Demo seed data is intended only for local development and testing.
- It includes simulated hospital and queue information.
- Demo hospital information must not be presented as verified live hospital data.
- Never run the demo seed script in a production environment.

---

## Running Backend Tests Locally

```bash
cd backend
pip install -r requirements.txt
python -m pytest tests -v
```

Tests use SQLite and in-memory Redis where configured, without requiring external services.

---

## Running Frontend Tests Locally

```bash
cd frontend
npm ci
npm run test
npm run build
```

---

## Train the Machine Learning Model

```bash
cd ml
pip install scikit-learn pandas numpy joblib
python datasets/generate_synthetic.py
python training/train_model.py
```

The trained model is saved as:

```text
ml/models/wait_time_model.joblib
```

The prediction service uses the trained model to estimate waiting times.

**Note:** The model is trained using synthetic data. Predictions are estimates and must not be treated as guaranteed waiting times.

---

## Kubernetes Deployment (Minikube)

### 1. Start Minikube

```bash
minikube start --cpus=4 --memory=8g --driver=docker
minikube addons enable ingress
```

### 2. Build images into the Minikube registry

```bash
eval $(minikube docker-env)

docker build -f infrastructure/docker/Dockerfile.backend \
  --build-arg SERVICE=auth \
  --build-arg PORT=8001 \
  -t carequeue-auth:latest ./backend
```

Repeat the build process for the other backend services as required by your deployment configuration.

### 3. Create namespace and secrets

```bash
kubectl apply -f infrastructure/kubernetes/namespace.yaml
```

Create a Kubernetes Secret using your own secure deployment values.

**Important:**
- Never commit real Kubernetes secrets to GitHub.
- Do not upload files containing encoded production credentials.
- Use a secure secrets-management solution for production deployments.

### 4. Apply Kubernetes manifests

```bash
kubectl apply -f infrastructure/kubernetes/configmap.yaml
kubectl apply -f infrastructure/kubernetes/postgres.yaml
kubectl apply -f infrastructure/kubernetes/redis.yaml
kubectl apply -f infrastructure/kubernetes/services.yaml
kubectl apply -f infrastructure/kubernetes/ingress.yaml
```

### 5. Run database migrations

Run the migration job using your configured backend image and secure database environment variables.

```bash
kubectl -n carequeue run migrate \
  --image=carequeue-auth:latest \
  --restart=Never \
  --env=DATABASE_URL=<YOUR_DATABASE_URL> \
  --env=SECRET_KEY=<YOUR_SECRET_KEY> \
  -- sh -c "alembic upgrade head"
```

Replace placeholders with actual deployment values. Do not commit those values to source control.

### 6. Using Helm (Optional)

Install the application:

```bash
helm upgrade --install carequeue infrastructure/helm/carequeue \
  --namespace carequeue \
  --create-namespace
```

For lite mode:

```bash
helm upgrade --install carequeue infrastructure/helm/carequeue \
  -f infrastructure/helm/carequeue/values.lite.yaml \
  --namespace carequeue
```

Configure production secrets through your secure deployment process rather than placing credentials directly in shell history or source files.

---

## Environment Variables Reference

| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | Yes | PostgreSQL connection string |
| `REDIS_URL` | Yes | Redis connection string |
| `SECRET_KEY` | Yes | JWT signing key (minimum 32 characters) |
| `ENVIRONMENT` | No | Application environment |
| `LOG_LEVEL` | No | Logging level |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | Access token lifetime |
| `REFRESH_TOKEN_EXPIRE_DAYS` | No | Refresh token lifetime |
| `CORS_ORIGINS` | No | Allowed frontend origins |
| `EMAIL_PROVIDER` | No | Email provider configuration |
| `RESEND_API_KEY` | If Resend enabled | Resend API key |
| `BREVO_API_KEY` | If Brevo enabled | Brevo API key |
| `SMS_ENABLED` | No | Enable SMS notifications |
| `SUPER_ADMIN_EMAIL` | No | Initial administrator email |
| `SUPER_ADMIN_PASSWORD` | No | Initial administrator password |
| `OVERPASS_API_URL` | No | Custom Overpass API endpoint |
| `NOMINATIM_BASE_URL` | No | Custom Nominatim endpoint |
| `GRAFANA_PASSWORD` | No | Grafana administrator password |
| `GOOGLE_MAPS_API_KEY` | If Places enabled | Server-side Google Places API key |
| `GOOGLE_MAPS_BROWSER_API_KEY` | If Maps enabled | Browser-restricted Google Maps API key |
| `VITE_GOOGLE_MAPS_API_KEY` | If frontend Maps enabled | Browser Maps key exposed at frontend build time |

**Security:** Frontend environment variables prefixed with `VITE_` are embedded into the browser bundle. Never place server-side secrets in frontend variables.

---

## Load Testing

```bash
pip install locust

locust -f tests/load/locustfile.py \
  --host http://localhost:80 \
  --users 50 \
  --spawn-rate 5 \
  --run-time 2m \
  --headless
```

**Note:** Results from local development environments are not production performance benchmarks. Use a properly configured PostgreSQL environment for meaningful performance testing. Do not publish fabricated benchmark figures.

---

## CI/CD

GitHub Actions workflows are defined in:

```text
.github/workflows/
```

| Workflow | Trigger | Actions |
|---|---|---|
| `ci-pr.yml` | Pull requests to main/develop | Python tests, frontend checks, Docker build validation and security scanning |
| `cd-deploy.yml` | Push to main | Test gate, image build and push, deployment and rollout verification |

### Required GitHub Secrets

Configure the following secrets under:

**GitHub Repository → Settings → Secrets and variables → Actions**

| Secret | Purpose |
|---|---|
| `SECRET_KEY` | JWT signing key |
| `DATABASE_URL` | Production PostgreSQL URL |
| `REDIS_URL` | Production Redis URL |
| `KUBECONFIG_B64` | Encoded Kubernetes configuration |
| `SUPER_ADMIN_EMAIL` | Optional initial administrator email |
| `SUPER_ADMIN_PASSWORD` | Optional initial administrator password |
| `GRAFANA_PASSWORD` | Grafana administrator password |

Never store production credentials, API keys, passwords or private certificates in source code or committed `.env` files.

---

## Production Deployment Checklist

Before deploying CareQueue to production:

- [ ] Configure strong database and Redis credentials.
- [ ] Generate a secure JWT signing key.
- [ ] Configure production environment variables.
- [ ] Restrict Google Maps API keys appropriately.
- [ ] Configure HTTPS and secure reverse-proxy settings.
- [ ] Configure database backups and recovery.
- [ ] Review authentication and authorization.
- [ ] Configure monitoring and alerting.
- [ ] Disable demo seed operations.
- [ ] Verify that hospital and queue data sources are trustworthy.
- [ ] Run security and functional tests.
- [ ] Verify that no secrets are included in public source code.

---

**CareQueue – Hospital Waiting-Time Intelligence Platform**

*Built to improve hospital queue visibility, waiting-time estimation and patient access to healthcare services.*