# Platform Showcase

A production-style containerized microservices stack deployed on Kubernetes with automated CI/CD, Nginx reverse proxying, deterministic memory load generation, and full-stack observability (Prometheus, Grafana, and Loki).

## Architecture

```text
[Load Generator / Client]
          │
          ▼ HTTP (:80)
┌───────────────────┐
│  Nginx Frontend   │ ──► JSON Access Logs ──► Promtail ──► Loki
└─────────┬─────────┘
          │ Proxy /api/* (:8000)
          ▼
┌───────────────────┐      ┌───────────┐
│  FastAPI Backend  │ ───► │   Redis   │
└─────────┬─────────┘      └───────────┘
          │ /metrics & JSON App Logs
          ▼
  Prometheus & Loki ───► Grafana Dashboard (12.5%+ Pod RAM Utilization)
```

## Key Features Demonstrated
- **Containerization & Orchestration:** Multi-replica FastAPI backend, Nginx reverse proxy, and Redis state store running on Kubernetes (`Kind`) with strict CPU/Memory requests and limits (`256Mi` backend limit).
- **CI/CD Automation:** GitHub Actions workflow validating infrastructure, building container images, spinning up an ephemeral Kubernetes cluster, and running automated load verification.
- **Observability & Log Aggregation:**
  - **Metrics:** `kube-prometheus-stack` with a custom `ServiceMonitor` scraping FastAPI `/metrics`.
  - **Logs:** Structured JSON logs emitted by both Nginx and Python FastAPI, collected by Promtail and queried in Loki.
  - **Load & Capacity Validation:** Python concurrent traffic generator (`scripts/generate_load.py`) driving backend working-set memory to **~12.5% of pod limits**.
- **Incident Troubleshooting & RCAs:** Documented root-cause analyses for Kubernetes image runtime loading, container crash debugging, and Helm sidecar datasource collisions in [docs/troubleshooting-rca.md](docs/troubleshooting-rca.md).

## Observability Dashboard & Proof of Load

![Grafana Dashboard Showing >12% Memory Utilization and Loki JSON Logs](docs/images/grafana.png)

## Quickstart

```bash
# 1. Create Kind cluster & load images
kind create cluster --name platform-showcase
docker build -t backend:v1 ./apps/backend
docker build -t frontend-nginx:v1 ./apps/frontend
kind load docker-image backend:v1 --name platform-showcase
kind load docker-image frontend-nginx:v1 --name platform-showcase

# 2. Deploy application stack
kubectl apply -f k8s/base/deployments.yaml

# 3. Deploy Prometheus, Grafana & Loki
helm repo add prometheus-community https://github.io
helm repo add grafana https://github.io
helm repo update

helm install kube-prometheus prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace \
  -f k8s/observability/prometheus-values.yaml

helm install loki grafana/loki-stack \
  --namespace monitoring \
  --set promtail.enabled=true \
  --set loki.persistence.enabled=false \
  --set loki.isDefault=false

kubectl apply -f k8s/observability/backend-servicemonitor.yaml

# 4. Generate traffic to push pod memory >= 12%
kubectl port-forward svc/frontend-nginx 8080:80 &
python3 scripts/generate_load.py --url http://localhost:8080/api/work --requests 100
```
## DevSecOps, Compliance & AWS Lifecycle Governance

Beyond runtime observability and MFT ingestion, this repository enforces production DevSecOps guardrails and AWS lifecycle management aligned with **SOC 2 Type II** and **PCI-DSS v4.0** requirements:

- **Automated Secrets Rotation & Encryption (`infra/terraform/devsecops_lifecycle.tf`):**
  - Customer-Managed KMS Keys (`aws_kms_key`) with automatic annual key rotation.
  - 30-day automated rotation for PostgreSQL and SFTP MFT credentials via AWS Secrets Manager and Python 3.12 Lambda (`aws_secretsmanager_secret_rotation`).
  - Strict TLS 1.2+ enforcement (`:443` Nginx TLS termination in Kubernetes, `aws:SecureTransport` deny policies on S3, and `Policy-Min-TLS-1-2-PFS-2023-10` on OpenSearch).
- **Least-Privilege Network & Posture Controls:**
  - Micro-segmented data-tier Security Groups (`data_tier_sg`) permitting ingress exclusively from backend application security groups on required ports (`5432`, `6379`, `443`).
  - Continuous compliance posture monitoring via AWS Security Hub (`CIS AWS Foundations` + `PCI-DSS` standards) and automated **Checkov** IaC/Kubernetes scanning in CI.
- **AWS Engine Lifecycle & Deprecation Prevention (`.github/workflows/devsecops-audit.yml`):**
  - CI policy gate blocks deprecated runtimes and data engines before merge, enforcing supported baselines across **RDS PostgreSQL (`16.4`)**, **ElastiCache Redis (`7.1`)**, **Lambda (`python3.12`)**, **OpenSearch (`2.15`)**, and **EMR (`emr-7.2.0`)**.
  - Operational zero-downtime upgrade procedures (RDS Blue/Green switchovers, ElastiCache online shard upgrades) are documented in [`docs/aws-lifecycle-upgrade-runbook.md`](docs/aws-lifecycle-upgrade-runbook.md).


## Agile Scrum & Engineering Workflow

Platform features, DevSecOps controls, and AWS lifecycle upgrades in this repository follow an iterative **Agile Scrum** workflow:

- **Backlog & Definition of Done:** Standardized [User Story](.github/ISSUE_TEMPLATE/user_story.md) and [Pull Request](.github/PULL_REQUEST_TEMPLATE.md) templates enforce acceptance criteria across IaC validation, Checkov security scans, Prometheus instrumentation, and runbook updates before merge.
- **Incremental Sprint Delivery:** Work is organized into 2-week sprints progressing from core Kubernetes autoscaling (`Sprint 1–2`) to TLS-hardened MFT persistence (`Sprint 3`) and SOC2/PCI compliance + AWS engine lifecycle gates (`Sprint 4`), detailed in [`docs/agile-scrum-delivery.md`](docs/agile-scrum-delivery.md).
- **Blameless Retrospectives -> CI Guardrails:** Every infrastructure failure debugged during sprint execution is captured as a root-cause analysis in [`docs/troubleshooting-rca.md`](docs/troubleshooting-rca.md) and codified into automated CI checks so regressions cannot recur.

