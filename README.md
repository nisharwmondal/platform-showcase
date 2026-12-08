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

