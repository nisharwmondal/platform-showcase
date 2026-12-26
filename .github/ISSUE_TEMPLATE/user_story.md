---
name: Infrastructure User Story
about: Sprint backlog item for platform, DevSecOps, or AWS lifecycle work
title: "[STORY] "
labels: ["sprint-backlog", "enhancement"]
---


## Acceptance Criteria
- [ ] Infrastructure-as-Code (`k8s/` or `infra/terraform/`) passes `terraform validate` and Checkov security scan.
- [ ] No deprecated AWS engines or runtimes introduced (verified by `devsecops-audit.yml`).
- [ ] Prometheus metrics (`/metrics`) and structured JSON logs emitted for the new path.
- [ ] Runbook or `README.md` documentation updated.

## Sprint Estimation & Metadata
- **Story Points:** `1 / 2 / 3 / 5 / 8`
- **Compliance / Lifecycle Tag:** `SOC2` | `PCI-DSS` | `AWS-Lifecycle` | `Reliability`

