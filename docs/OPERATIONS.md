# Operations, SLOs and Recovery

All production objectives below are design targets. The running SQLite prototype has no measured availability, distributed tracing, Kafka delivery guarantees or automatic failover.

## Service Objectives and Budgets

| Service | p50/p95/p99 target ms | Availability | Peak TPS design | Dependency |
| --- | --- | --- | --- | --- |
| Ingestion | 5/10/15 overhead | 99.99% | 3000 | Durable receipt store |
| Rules | 5/15/20 | 99.99% | 3000 | Versioned snapshot and window state |
| Anomaly | 2/6/10 | 99.9% | 3000 | Warm artifact and features |
| Graph | 10/30/50 | 99.9% | 3000 cached | Bounded query/cache watermark |
| Risk | 3/6/10 | 99.99% | 3000 | Decision database and signals |
| Profile | 2/5/10 | 99.9% | 3000 | Redis/PostgreSQL |
| Reference | 1/3/5 cached | 99.9% | 3000 cached | Signed versioned cache |
| Cases | 50/150/300 | 99.9% | 30 | Case database and bank adapter |
| Notifications | 50/200/500 enqueue | 99.9% | 3000 enqueue | Durable queue, provider separate |
| Audit | 20/50/100 ingest | 99.99% durable outbox | 15000 events | Evidence store |
| Analytics | 50/150/300 query | 99.9% | 100 | CQRS projection |

A provisional internal critical-path budget: receipt/normalization 10ms + feature/reference fetch 10ms + parallel detection max(20,10,50)ms + aggregation/commit 15ms + network/serialization reserve 15ms = 100ms. This is a deadline allocation, **not a mathematical proof that summing p99s gives aggregate p99**. End-to-end target p50<50ms, p95<150ms, p99<200ms includes ingress/client transport. Measure actual histograms and trace spans at peak, with warm/cold conditions and failures. A 30-day 99.99% time budget corresponds to 4.32 minutes; availability SLI is valid durable decisions / valid submissions, with unknown outcomes explicitly counted as failures until reconciled. Exhausted error budget freezes non-remediation releases.

## Metrics, Logs and Traces

Four Grafana design dashboards cover transaction throughput/latency/errors; detection outcomes/fallback/drift/label-mature recall; case backlog/age/resolution; and infrastructure CPU/memory/database/consumer lag. Configured production metrics not exported by the local runtime must be instrumented before dashboards can be claimed working. Runtime exports only fraud_transactions_total, fraud_flagged_transactions_total and fraud_average_latency_ms. Its latency excludes HTTP and commit, as declared in the decision.

Structured logs: timestamp UTC, severity, service, version, environment, trace_id, span_id, event, error_class and duration_ms. Never payloads, credentials, PANs or unbounded personal identifiers. Operational log retention proposal 30 days hot/90 days restricted archive, subject to approved policy; regulatory evidence is a separate store. Trace W3C context through HTTP/gRPC and Kafka headers. Proposed 1% head sampling plus tail sampling for errors/deadlines, bounded collector buffers; trace loss cannot remove durable audit records. Avoid card/transaction IDs as metrics labels.

## Alert Runbooks

| Alert | Severity and trigger | Diagnosis | Remediation and recovery |
| --- | --- | --- | --- |
| Pipeline unavailable | P1 sustained failure/zero healthy instances | Compare ingress health, receipt writes, decision writes and dependency traces | Page payments/SRE; stop rollout, preserve receipts, route only to fenced healthy region; synthetic durable-decision checks recover |
| Evidence delivery stalled | P1 oldest durable outbox age exceeds approved bound | Check outbox growth, sink access, DLQ and storage quota | Restore sink/credentials, preserve backlog, suspend approvals if buffer bound reached; replay deduplicated and reconcile counts |
| Latency breach | P2 p99>200ms for 5min | Compare traffic, lock waits, inference and graph spans | Roll back offending version, shed load with 429, cap graph work; recover below threshold for 10min |
| Consumer lag | P2 >10000 records per partition for 5min | Check poison record, processing rate, skew, broker health | Fix poison via restricted DLQ, increase consumers up to partitions, replay with dedup; watermark within freshness bound |
| Service errors | P2 >1% 5xx for 5min with minimum volume | Inspect deployment delta, safe error classes, dependency health | Halt canary/rollback and activate approved fallback; recover under 0.1% for 10min |

P1 routes to on-call pager and escalates after 5 minutes; P2 to operations channel and owner after 30 minutes. P3 drift/FPR trend goes to daily risk review, P4 costs to weekly review. Provider credentials/receivers remain environment-specific. Do not page on purported online recall before labels mature. Each incident records timeline, owner, affected IDs, reconciliation outcome and follow-up review.

## Deployment and DR

CI stages: unit/contract tests -> schema/config validation -> reproducible image build -> vulnerability scan/SBOM -> staging integration -> signed artifact -> approved rollout. Rules use blue-green immutable snapshots; ML uses 5/25/50/100% canary with technical gates and separate mature-label accuracy gates; ingestion uses rolling update and graceful drain. Database changes use expand-contract and reversible application versions, not destructive rollback migrations.

Tier1 ingestion/rules/risk: RPO<1min, RTO<5min targets; tier2 case/notifications/analytics: RPO<15min/RTO<30min; tier3 admin/reporting: RPO<1h/RTO<4h. Same-region synchronous quorum protects acknowledged writes; async cross-region replication does not guarantee an RPO without measured lag gates. Kafka MirrorMaker translates offsets but does not create cross-cluster exactly-once execution.

Failover sequence: incident commander and payments owner authorize -> verify standby replication checkpoint/lag -> fence old writers and external card-control workers -> promote databases -> validate translated offsets and inbox state -> switch ingress with TTL awareness -> run known-ID decision/case/evidence checks -> admit traffic gradually -> reconcile receipts with missing decisions and unknown bank operations. If standby freshness is outside objective, explicitly report potential loss and do not silently accept stale approvals. Failback requires reverse replication and a planned drain/fence cycle, never two active writers. Quarterly restore drills compare record counts, transaction IDs, audit checkpoint signatures and measured elapsed recovery.

## Five Chaos Experiments

| Injection in staging | Expected behavior | Acceptance evidence | Detection |
| --- | --- | --- | --- |
| Terminate ingestion pod mid-request | Retry same ID yields one durable decision | Receipt/decision/outbox count reconciliation, no duplicate authorization | Throughput/error/latency dashboard |
| Partition anomaly from Risk | Deadline expires and policy fallback marked | No silent zero-risk substitution; bounded response time | Fallback counter and trace timeout |
| Inject 200ms graph latency | Graph deadline/circuit breaker prevents cascading wait | Deadline bounded, freshness missing flag and safety margin | Graph latency/fallback panels |
| Stop one Kafka broker | ISR quorum still accepts; consumers rebalance | No loss of acknowledged events; duplicates deduplicated | Broker ISR and consumer lag |
| Fail decision primary database | Writes pause then fenced replica promotion | Unknown outcomes reconcile; no false approval on failed commit | DB errors, replication lag, decision success |

Actual results: **not executed**. Abort experiments on unbounded queue growth, data-integrity mismatch or error-budget burn above approved limits. Readiness alone does not prove zero message loss: acknowledgement ordering, durable outbox, offset commits and deduplication must all be exercised.
