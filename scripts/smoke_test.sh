set -euo pipefail

echo "Validating Kubernetes Pods and Endpint Readiness"
kubectl get pods -o wide

echo "Validating SSL/TLS Certificate expiry and Protol"
echo | openssl s_client -connect localhost:8443 -servername showcase.local 2/dev/null | openssl x509 -noout -subject -dates

echo "Validating HTTPS Reverse Proxy and Backend Health"
curl -sk https://localhost:8443/api/health | grep '"status":"healthy"'

echo "Validating Internet TCP connectivity (Postgres and SFTP)"
BACKEND_POD = $(kubectl get pod -l app=backend -jsonpath='{.items[0].metadata.name}')
kubectl exec "$BACKEND_POD" -- python3 -c "import socket; s=socket.create_connection(('postgres',5432), 3); print('Postgres TCP 5432:OK')"
kubectl exec "$BACKEND_POD" -- python3 -c "import socket; s=socket.create_connection(('sftp-mft', 22), 3); print('sftp-mft TCP 22: OK;')"


echo "Validation Smoke Test completed"
