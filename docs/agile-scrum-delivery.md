# Agile Scrum Delivery & Sprint History

This repository is managed using **2-week Scrum Sprints**, pairing iterative platform delivery with blameless incident retrospectives.

## Sprint Cadence & Ceremonies
- **Sprint Planning:** Backlog items sized in Fibonacci story points (`1–8`) with explicit security and observability acceptance criteria.
- **Daily Async Standups & Pair Debugging:** Blockers (such as CI Kind timeouts or SFTP chroot hangs) surfaced early and tracked via GitHub Issues.
- **Sprint Review & Demo:** Live end-to-end validation executed automatically in GitHub Actions against an ephemeral Kubernetes cluster.
- **Blameless Sprint Retrospective:** Production-like failures encountered during sprints are documented in [`docs/troubleshooting-rca.md`](troubleshooting-rca.md) and converted into permanent CI guardrails.

---

## Completed Sprint History

| Sprint | Goal & Theme | Delivered Stories (Highlights) | Points | Retro Action Item Added |
| :--- | :--- | :--- | :---: | :--- |
| **Sprint 1** | Core Platform & Observability | FastAPI backend, Nginx reverse proxy, Redis counter, Prometheus `/metrics`, Kind CI/CD | 13 | Added `readinessProbe` + `metrics-server` TLS patch to CI |
| **Sprint 2** | Autoscaling & Capacity Resilience | Memory-based HPA (`12%` threshold, `2 -> 5` replicas), 60s TTL buffer purge, scale-down stabilization | 8 | Added load-test verification step in GitHub Actions |
| **Sprint 3** | Zero-Trust TLS & MFT Batch Persistence | Nginx `:443` TLS termination, PostgreSQL `mft_settlements`, `atmoz/sftp` `/api/mft/ingest` | 13 | Fixed container `ulimit -n` (`2.1B -> 1024`) to prevent SFTP chroot hangs |
| **Sprint 4** | DevSecOps Compliance & AWS Lifecycle | KMS CMK rotation, 30-day Secrets Manager rotation, Security Hub CIS/PCI, RDS 16.4 / Redis 7.1 / OpenSearch 2.15 / EMR 7.2.0 CI gate | 13 | Enforced automated Checkov + EOL runtime policy check on every PR |

