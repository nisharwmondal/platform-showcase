# Engineering Troubleshooting & Root-Cause Analysis (RCA) Log

During the local deployment and observability integration of this platform on Kubernetes (Kind), three real-world infrastructure issues were encountered and resolved.

---

## Incident 1: `ErrImageNeverPull` on Local Kind Cluster

### Symptom
Pods for both `backend` and `frontend-nginx` remained stuck in `ErrImageNeverPull` after running `kind load docker-image`.

### Root Cause
1. The local Kind cluster was created under the name `platform-showcase` (`platform-showcase-control-plane`), while the `kind load` command targeted a mismatched cluster name (`sre-showcase`).
2. Because `imagePullPolicy: Never` was configured to prevent external registry lookups, `kubelet` rejected the pods when `containerd` inside the Kind node lacked the local tarballs.

### Resolution & Verification
Loaded the images explicitly into the target cluster node and verified presence directly inside the node's container runtime (`crictl`):
```bash
kind load docker-image backend:v1 --name platform-showcase
kind load docker-image frontend-nginx:v1 --name platform-showcase
docker exec platform-showcase-control-plane crictl images
kubectl delete pod -l app=backend,app=frontend-nginx
```

---

## Incident 2: Backend `CrashLoopBackOff` (`SyntaxError` in Container Entrypoint)

### Symptom
`backend` pods entered `CrashLoopBackOff` immediately after image load.

### Root Cause
Inspecting container logs (`kubectl logs -l app=backend`) revealed a Python `SyntaxError` on line 15 (`por6379` instead of `port=6379` positional argument following a keyword argument).

### Resolution & Verification
Corrected the keyword argument in `apps/backend/app.py`, rebuilt the Docker image, reloaded it into Kind's `containerd` runtime, and verified Uvicorn startup logs:
```bash
docker build -t backend:v1 ./apps/backend
kind load docker-image backend:v1 --name platform-showcase
kubectl delete pod -l app=backend
kubectl logs -l app=backend
```

---

## Incident 3: Grafana Startup Failure (`Only one datasource per organization can be marked as default`)

### Symptom
`kubectl port-forward` to Grafana failed with `connection refused` on port `3000`. Container logs (`-c grafana`) showed `Datasource provisioning error: datasource.yaml config is invalid. Only one datasource per organization can be marked as default`.

### Root Cause
In `kube-prometheus-stack`, the `grafana-sc-datasources` sidecar dynamically watches all `ConfigMap` objects in the `monitoring` namespace labeled `grafana_datasource=1`. Installing `grafana/loki-stack` provisioned a secondary `ConfigMap` (`loki-loki-stack`) with `isDefault: true`, colliding with Prometheus's default datasource configuration.

### Resolution & Verification
Upgraded the `loki-stack` Helm release with `--set loki.isDefault=false`, verified that only Prometheus retained `isDefault: true` across all `grafana_datasource=1` ConfigMaps, and restarted the Grafana deployment:
```bash
helm upgrade loki grafana/loki-stack \
  --namespace monitoring \
  --set promtail.enabled=true \
  --set loki.persistence.enabled=false \
  --set loki.isDefault=false

kubectl get configmap -n monitoring -l grafana_datasource=1 -o yaml | grep -E "name:|isDefault:"
kubectl rollout restart deployment/kube-prometheus-grafana -n monitoring
```

