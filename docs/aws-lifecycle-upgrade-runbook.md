# AWS Engine Lifecycle & Zero-Downtime Upgrade Runbook

## 1. Pre-Upgrade Governance & Deprecation Tracking
- **Automated CI Gate:** `.github/workflows/devsecops-audit.yml` blocks pull requests referencing EOL engines (`postgres:11/12`, `python3.8/3.9`, `Elasticsearch_7`, `emr-6.x`).
- **AWS Health & Security Hub:** Subscribe to AWS Health `AWS_RDS_PERSISTENT_LIFECYCLE_NOTIFICATION` and `AWS_LAMBDA_RUNTIME_DEPRECATION` events 90 days prior to standard support end dates.

---

## 2. RDS PostgreSQL Major Version Upgrade (Blue/Green Deployment)
**Target:** PostgreSQL 13/14 -> **PostgreSQL 16.4** (Zero-downtime logical replication cutover)

1. **Pre-Checks:**
   - Verify `rds.logical_replication = 1` in the custom DB parameter group.
   - Audit unsupported extensions and deprecated data types using `pg_upgrade --check` in staging.
   - Confirm automated snapshot backup completed within the last 15 minutes.
2. **Blue/Green Provisioning:**
   - Create an RDS Blue/Green Deployment targeting `engine_version = "16.4"`.
   - Wait for Green replica lag (`ReplicaLag`) to reach `< 100ms` and run read-only smoke queries against the Green endpoint.
3. **Switchover (< 5 seconds write pause):**
   - Execute `aws rds switchover-blue-green-deployment --blue-green-deployment-identifier <id> --switchover-timeout 300`.
   - Verify application connection pools (`backend` pods) reconnect automatically via the primary DNS endpoint without manual secret changes.
4. **Rollback Plan:**
   - Prior to switchover: delete the Green environment with zero impact on Blue.
   - Post-switchover: promote retained Blue snapshot or fail back via reverse logical replication if schema changes are backward-compatible.

---

## 3. ElastiCache Redis Upgrade (Online Cluster Migration)
**Target:** Redis 6.x -> **Redis 7.1** (In-transit TLS + at-rest KMS enabled)

1. **Validation:**
   - Confirm `transit_encryption_enabled = true` and `at_rest_encryption_enabled = true` on target parameter group (`default.redis7.cluster.on`).
   - Check `Evictions` and `EngineCPUUtilization` are `< 60%` before initiating online upgrade.
2. **Execution:**
   - Trigger `modify-replication-group` with `--engine-version 7.1 --apply-immediately`.
   - ElastiCache provisions Redis 7.1 nodes shard-by-shard, syncs replication streams, and promotes replicas with no endpoint change.
3. **Verification:**
   - Confirm `GET /api/work` increments `work_hits` cleanly over TLS and `redis_connected_clients` stabilizes across all `backend` pods.

---

## 4. OpenSearch, Lambda & EMR Lifecycle Upgrades

| Service | Deprecated Baseline | Target Standard | Cutover & Verification Strategy |
| :--- | :--- | :--- | :--- |
| **OpenSearch** | Elasticsearch 7.x / OS 1.x | **OpenSearch 2.15** | Enable UltraWarm/snapshot to S3, run in-place upgrade eligibility check, enforce `Policy-Min-TLS-1-2-PFS-2023-10`. |
| **Lambda** | Python 3.8 / 3.9 | **Python 3.12** | Update Terraform `runtime = "python3.12"`, deploy canary alias (`10% -> 100%`), validate Secrets Manager rotation invocation. |
| **EMR** | `emr-6.x` | **emr-7.2.0** | Spin up parallel transient `emr-7.2.0` cluster with KMS security config, run PySpark parity test on S3 settlement parquet files, swap Airflow/Step Functions DAG target. |

