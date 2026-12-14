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
---

## Incident 4: Docker Build Credential Helper Failure in WSL 2 (`error getting credentials - err: exit status 1`)

### Symptom
`docker build` failed while pulling base image metadata (`python:3.11`) with `error getting credentials - err: exit status 1`.

### Root Cause
In WSL 2, `~/.docker/config.json` referenced `"credsStore": "desktop.exe"`, which failed when Docker Desktop's Windows credential bridge was unreachable or signed out.

### Resolution & Verification
Backed up `~/.docker/config.json`, cleared the `credsStore` property for anonymous Docker Hub pulls, and verified clean image builds:
```bash
cp ~/.docker/config.json ~/.docker/config.json.bak
sed -i 's/"credsStore": *"[^"]*"/"credsStore": ""/g' ~/.docker/config.json
docker build -t backend:v4.0.0 ./apps/backend
```

---

## Incident 5: HPA Failed to Scale Down After Load (`MEMORY_BUFFER` Retention)

### Symptom
After scaling `backend` pods from `2` to `5` under load, replicas remained at `5` long after traffic stopped.

### Root Cause
`MEMORY_BUFFER` stored allocated byte chunks indefinitely in Python heap memory without expiration, keeping pod working-set memory above the `12%` HPA target threshold.

### Resolution & Verification
Added a 60-second TTL expiration check (`purge_expired()`) triggered during health/metrics scrapes and tuned `behavior.scaleDown.stabilizationWindowSeconds: 30` in `k8s/base/hpa.yaml`, confirming replicas scaled back down from `5` to `2` once idle RAM was released.

---

## Incident 6: Nginx TLS Startup Failure (`cannot load certificate "/etc/nginx/certs/tls.cert"`)

### Symptom
`frontend-nginx:v4.0.0` crashed on startup with `BIO_new_file() failed ... No such file or directory: calling fopen(/etc/nginx/certs/tls.cert, r)`.

### Root Cause
Kubernetes `tls` secrets mount certificate files using the standard key name `tls.crt`, whereas `nginx.conf` referenced `tls.cert`.

### Resolution & Verification
Corrected `ssl_certificate` to `/etc/nginx/certs/tls.crt` in `apps/frontend/nginx.conf`, rebuilt `frontend-nginx:v4.0.0`, and verified the TLS handshake and certificate validity dates using `openssl s_client -connect localhost:8443`.

