# ShieldPay Fraud Detection: Master Architecture

Assessment source: `463549C_Real_Time_Fraud_Detection_Microservices_Architecture.pdf`, 43 printed pages, project 463549C. This is an AI-generated architecture draft for review, not a certified production system or an assessment submission. Day numbers below are curriculum organization, not elapsed development days. See [AI disclosure](AI_USAGE.md) and [session log](../daily-commits/BUILD_SESSION.md).

## Executive Decision

**Runtime status update:** the sections below preserve the original design
baseline. Kafka and Neo4j are now running, and stateless gRPC scoring has been
implemented. Use [the implementation checklist](IMPLEMENTATION_CHECKLIST.md)
and [migration evidence](MIGRATION.md) for current verified status; older
"not deployed" statements below describe the original baseline.

Keep the local demonstration deliberately small: a **single FastAPI process, SQLite database, and static browser frontend** demonstrate rules, statistical anomaly scoring, shared-device relationships, weighted decisions, cases, and audit records. These are modules, not independently deployed microservices. Statistical scoring is not a trained ML model; a SQLite hash chain is not administrator-proof storage. Real payments, customer messaging, regulatory filings, cloud deployment and trained-model serving are not enabled by this package.

The production **DESIGN** decomposes this into 11 bounded contexts with independent data ownership. Use synchronous, deadline-bounded detection with asynchronous outbox publication for downstream projections. Approve migration in gates, not as a big-bang replacement. All performance, accuracy, resilience and cost figures below are targets or assumptions, never measured achievements.

## Contents and Traceability

P = prototype capability described by the implementation contract, D = design documented, V = independent verification or deployment pending. A P mark is not evidence of production readiness. Supporting API/configuration files outside this documentation package must be validated separately.

| Day / requirement | PDF pages | Evidence | Honest status / remaining work |
|---|---|---|---|
| [1 Domain and legacy](#day-1-domain-and-legacy) | 18-19, 27-28 | [52-term glossary](GLOSSARY.md), [legacy analysis](LEGACY_ANALYSIS.md) | D; no real legacy source examined |
| [2 Boundaries](#day-2-service-boundaries) | 4-6, 28 | 11-service table; [C4](../diagrams/C4.md) | D; services not deployed |
| [3 C4 and persistence](#day-3-c4-and-persistence) | 29 | C4 L1/L2 and four L3 diagrams | D; Mermaid source only, image exports pending |
| [4 Kafka](#day-4-events-and-topics) | 30 | [topic design](EVENT_ARCHITECTURE.md) | D; no broker validation |
| [5 API contracts](#day-5-contracts) | 30-31 | API policy below; `api-specs/` supporting contracts | P/D; production conformance pending |
| [6 Event storming](#day-6-sagas-and-cqrs) | 31-32 | [60-event catalog](EVENT_ARCHITECTURE.md), [event diagram](../diagrams/EVENT_STORMING.md) | D; workflows and projections not deployed |
| [7 Rules](#day-7-rule-lifecycle) | 9, 32 | [detection design](DETECTION_DESIGN.md), supporting `configs/` | P basic evaluation; governance/backtests D |
| [8 ML](#day-8-ml-and-features) | 10, 33 | Serving and feature design | P statistical only; training/evaluation V |
| [9 Graph](#day-9-graph-analysis) | 11-12, 33-34 | [schema and five queries](GRAPH_DESIGN.md) | P shared-device only; Cypher execution V |
| [10 Security](#day-10-security-and-compliance) | 14, 35 | [control mapping](SECURITY_COMPLIANCE.md) | D; no certification or penetration test |
| [11 Gateway](#day-11-gateway) | 14-15, 35 | Rate limits/auth policy | D; prototype API key is not OAuth/RBAC |
| [12 Monitoring](#day-12-monitoring) | 15, 35 | [operations](OPERATIONS.md), dashboards/runbooks | D; telemetry deployment V |
| [13 SLOs](#day-13-observability-and-slos) | 29, 36 | Budgets, logging and tracing | D; load tests and uptime history V |
| [14 Delivery/DR](#day-14-delivery-disaster-recovery-and-cost) | 16-17, 36 | Operations, [cost](COST_MODEL.md), [deployment diagram](../diagrams/DEPLOYMENT.md) | D; five chaos experiments unexecuted |
| [15 Assembly](#day-15-review-and-presentation) | 36-41 | [errors](ERROR_DETECTION.md), [15-minute deck](../presentation/BOARD_PRESENTATION.md) | Draft present; user customization, exports and rehearsal V |

## Day 1: Domain and Legacy

The fictional issuer processes 2.4 million transactions/day, or 2,400,000/86,400 = **27.78 average TPS**, not 50,000 sustained TPS. Assume a 300 TPS initial peak and 3,000 TPS future stress target; 10x daily volume is 24m/day, 277.78 average TPS. Peak and sustained volume must not be conflated. The 340% attempt increase and INR 53 crore quarterly loss are scenario inputs, not observed business results.

Legacy priorities: close the 15-minute scoring gap, isolate analytical database load, externalize hard-coded rules, and add response ownership. The [legacy analysis](LEGACY_ANALYSIS.md) maps business capabilities and strangler sequencing. CP, CNP, UPI social engineering, account takeover and synthetic identities require different signals; abnormal activity alone is not proof of fraud.

## Day 2: Service Boundaries

Each row is a production deployment boundary. PostgreSQL instances may initially share a managed cluster for cost, but credentials, databases and ownership remain separate; no cross-service SQL joins. Team names are proposed ownership groups, not actual staffing. Six product squads of four plus six platform/security/data staff = 30 engineers; squads can own multiple related services.

| Service / owner | Responsibility and owned data | Planned stack / API | Consumed events | Boundary benefit and cost |
|---|---|---|---|---|
| Ingestion / Payments | Normalization, transaction ID and idempotency records, outbox | Go/gRPC + REST; PostgreSQL; SubmitTransaction | ReferenceUpdated cache refresh | Isolates channel protocol changes; adds adapter maintenance |
| Rules / Decisioning | Versioned rule sets, compiled cache, window state | Java; PostgreSQL + Redis; Evaluate | TransactionEnriched, RuleActivated | Independent deterministic policy releases; window replay complexity |
| Anomaly / ML | Model releases, inference metadata, prediction records | Python/ONNX CPU; object registry + PostgreSQL; Score | FeaturesUpdated, ModelApproved | Independent model cadence; training-serving skew risk |
| Graph / Relationships | Tokenized entity graph and signal snapshots | Java/Neo4j; AnalyseRelationships | TransactionEnriched, FraudConfirmed | Traversal-specific scaling; stale projection risk |
| Risk / Decisioning | Immutable decision versions, thresholds and signal provenance | Go/PostgreSQL; ComputeScore | ThresholdChanged | One decision authority; fan-out dependency management |
| Cases / Investigation | Case state, assignments, investigation saga state | Python/PostgreSQL; Cases API | ReviewRequested, FraudConfirmed | Human workflow isolation; eventual delivery needs reconciliation |
| Notifications / Experience | Templates, delivery attempts and deduplication IDs | Go/PostgreSQL; RequestDelivery | NotificationRequested, CaseResolved | Vendor failures isolated; delivery ambiguity remains |
| Audit / Assurance | Evidence manifests, integrity checkpoints, audit index | Go/PostgreSQL + retention-locked object storage; QueryEvidence | All accepted domain events | Separate trust domain; key/retention operations cost |
| Profile / Customer Data | Behavioral profiles and feature snapshots | Python/PostgreSQL + Redis; GetProfile, GetFeatures | TransactionEnriched, CaseResolved | Consistent feature definitions; eventual update lag |
| Reference / Customer Data | MCC, BIN, watchlist, FX and risk-table releases | Python/PostgreSQL; GetReference | Approved external feed import | Central provenance; cached consumers must track versions |
| Analytics / Assurance | Five rebuildable CQRS projections | Java Kafka Streams + TimescaleDB; Metrics API | Decisions, labels, cases, rule/model events | Removes heavy reads; freshness and correction complexity |

Context relationships: Ingestion supplies published transaction language to detection consumers; Risk consumes Rules/Anomaly/Graph as customer-supplier contracts; Notifications conforms to requested templates without interpreting risk policy. Profile and Reference supply versioned snapshots. Audit subscribes rather than synchronously calling every publisher. Cases uses an anti-corruption adapter to the **external** card-management/core-banking system; it is not a twelfth internal card service. Shared kernel is restricted to envelope identifiers and currency units, not business entities.

## Day 3: C4 and Persistence

[C4 source](../diagrams/C4.md) includes context, container and Ingestion/Rules/Anomaly/Risk component views. Mermaid flowcharts express C4 levels with explicit boundaries; no PNG/SVG exports are claimed. Relational storage preserves local transactions and optimistic version checks. Redis is a disposable projection/cache, never the decision authority. Neo4j is chosen for bounded traversals and Cypher operability, not a claim that all queries are constant-time. TimescaleDB supports time-bucketed analytics at the proposed scale; Cassandra is deferred until measured write volume warrants operational cost. Elasticsearch is a log-search index, not an evidence authority.

Persist transaction receipt before claiming acceptance. Risk persists decision and its outbox atomically in its own database. This is **not** an ACID transaction across services. A receipt can exist without a decision, so ingestion reconciliation polls outstanding receipts by ID and resumes the same decision request. Unique `(tenant_id, transaction_id, decision_version)` and inbox event IDs make retries safe. Never return an approval until its authoritative decision is durably committed.

## Day 4: Events and Topics

The [event architecture](EVENT_ARCHITECTURE.md) defines topology, keys, partitions, retention and consumer groups. Kafka is downstream distribution and replay infrastructure, not an administrator-immutable audit store. Domain event time, processing time, schema version, producer and trace context are distinct fields. Sensitive identifiers use tenant-scoped tokenization or keyed pseudonyms; a raw PAN hash is not anonymization.

## Day 5: Contracts

External production API uses `/api/v1/transactions`, `/transactions/{id}/risk-score`, `/cases`, `/cases/{id}/decision`, `/rules` and `/dashboard/metrics`. Use integer minor currency units and ISO currency codes; normalize channel and country enums. Require tenant-scoped idempotency keys for submission and compare canonical payload hashes: same key/same payload returns prior result, different payload returns 409. A timeout is unknown completion, not a decline. Offer status lookup and retry using the same key. Tenant access must be enforced for both lookup and writes.

Production errors use `{code,message,trace_id,retryable}` without sensitive payloads; 400 invalid syntax, 401 invalid identity, 403 wrong scope, 404 absent/inaccessible resource, 409 conflict, 422 semantic validation, 429 rate limited and 503 temporarily unavailable. Lists use opaque cursor pagination and bounded page size. Cases require expected version/ETag for competing analyst writes. Notification delivery and card freezing require stable operation IDs.

Internal RPCs are Evaluate, Score, AnalyseRelationships, ComputeScore, GetProfile/UpdateProfile and GetFeatures (Profile-owned). Carry remaining deadline, tenant and trace context. Do not retry critical-path inference blindly; one bounded transport retry is permitted only when both idempotency and deadline permit it. `INVALID_ARGUMENT`, `PERMISSION_DENIED`, `DEADLINE_EXCEEDED`, `UNAVAILABLE` and `ABORTED` must have explicit mappings. Machine-readable files in `api-specs/` are design contracts, not proof the local REST prototype exposes gRPC. Prototype request shapes can differ from proposed production minor-unit schemas and need adapters.

## Day 6: Sagas and CQRS

[Catalog and workflows](EVENT_ARCHITECTURE.md) enumerate 60 events, commands, aggregates, policies and read models. Transaction scoring itself is an orchestration of reads plus a durable decision, not a distributed debit transaction. Investigation and blocking workflows operate on external card controls. Compensation is a new, auditable business action, never deletion of history. Three explicit reversible responses are conditional unfreeze, case cancellation and correction notification; permanent blocking is not automatically undone.

## Day 7: Rule Lifecycle

[Detection design](DETECTION_DESIGN.md) defines draft/review/approved/active/deprecated/retired, immutable versions, maker-checker authorization, atomic rule-set snapshots and point-in-time replay. Prototype rule editing is not the full approval lifecycle. Production evaluators bound nesting depth, expression size, regex execution and evaluation time, deliberately rejecting the PDF's unsafe unlimited nesting interpretation. A timeout yields an unavailable signal, not a clean bill of health.

## Day 8: ML and Features

The proposed model is a trained, calibrated gradient-boosted tree (LightGBM exported to ONNX after parity testing), with logistic regression baseline and an Isolation Forest challenger. The prototype instead uses transparent statistical heuristics and must display `trained:false`. Train with time-separated, customer-group-aware evaluation and mature labels. A 5% canary measures serving reliability immediately, not confirmed detection accuracy. Daily model reports label transaction cohorts and maturity dates. Full training, actual artifacts, model cards and performance results remain pending.

## Day 9: Graph Analysis

[Graph design](GRAPH_DESIGN.md) specifies nine entity types, relationship provenance, five Cypher patterns and worked expected results. Async updates target 1-5 seconds; record graph watermark on each decision. A cold/stale graph does not mean no fraud links. Bounded online lookups use cached graph signals; expensive community algorithms run offline. The local shared-device visualization is not Neo4j or community detection.

## Day 10: Security and Compliance

[Security design](SECURITY_COMPLIANCE.md) maps proposed controls to PCI DSS requirement families, India residency and privacy duties. No claim of PCI certification, RBI approval or GDPR compliance is made. Separate data and control planes, deny service calls by default, use short-lived workload credentials and require independent authorization beyond mTLS. Store no CVV, PIN, OTP or full PAN in events, logs or the demo. Compliance/legal review determines retention by record class and jurisdiction; the PDF's blanket seven-year rule is not used as legal advice.

## Day 11: Gateway

Planned OAuth2 client credentials for institutions, OIDC + MFA for analysts; validate issuer, audience, expiry, algorithm allowlist and key rotation. Gateway authorization does not replace service-side checks. Five limiter tiers: merchant contracted 100/1000 TPS with bounded bursts; untrusted IP 50/minute with NAT-aware exceptions; admin writes 30/minute per principal; global initial admission 300 TPS and tested future 3000; adaptive reduction only after attack evidence and human-approved guardrails. Distributed Redis counters use atomic scripts and TTL; on Redis failure use conservative per-instance emergency limits, not unlimited admission. Return 429 with reset/retry hints. Do not cache tenant-sensitive responses without identity-aware keys; initial production design disables decision caching to avoid stale revisions.

## Day 12: Monitoring

[Operations](OPERATIONS.md) defines four dashboards and P1/P2 runbooks. Track fallback rate, unknown outcomes and label maturity alongside latency. An observed increase in declines is not evidence of improved detection. Alert on traffic collapse only relative to expected traffic. Every alert has an owner, a deduplication key and a recovery condition.

## Day 13: Observability and SLOs

Target pipeline p50 <50ms, p95 <150ms, p99 <200ms, with a narrower 100ms internal decision deadline. These are not contradictory when external transport and admission are explicitly excluded from the internal budget. OTP completion and manual investigation are separate workflows, not 100ms RPCs. Availability goal is 99.99% valid decision responses over a rolling 30-day window; degraded decisions are counted separately and must satisfy approved policy. At 30 days the time equivalent of 0.01% is **4.32 minutes**. No uptime sample supports this yet. Full hop budgets and measurement boundaries are in Operations.

## Day 14: Delivery, Disaster Recovery and Cost

Proposed deployment: three Mumbai availability zones plus a warm Hyderabad standby, all relevant replicas, backups, logs and keys resident in India. Singapore is not a blanket DR destination for Indian payment records. India residency alone does not prove compliance; provider services, support access and applicable rules need review. [Deployment topology](../diagrams/DEPLOYMENT.md) and [DR runbook](OPERATIONS.md) specify fencing, lag gates and reconciliation.

[Cost model](COST_MODEL.md) estimates USD 15,111.36/month including contingency for initial workload under stated unit prices, excluding engineering, tax and regulated vendor fees. It is a planning worksheet, not a cloud quote. Five chaos designs test pod loss, network partition, injected inference latency, broker failure and database failover; none has been executed for the production design.

## Day 15: Review and Presentation

Read [four case studies](CASE_STUDIES.md), [PDF corrections](ERROR_DETECTION.md), [AI disclosure](AI_USAGE.md), and [15-minute board deck](../presentation/BOARD_PRESENTATION.md). The [single-session log](../daily-commits/BUILD_SESSION.md) maps this build to the 15 planned curriculum days without inventing commits or hours. No repository transfer, publication or external submission was performed.

Self-review uses PDF p.20 weights (150 decomposition + 200 communication + 200 detection + 150 security + 150 operations + 150 delivery = 1000) as coverage buckets, not an awarded score. Part F p.43 lists seven dimensions without a detailed allocation; do not invent an assessor grade. Coverage is strongest in design reasoning; feasibility remains conditional on validation, model evidence and operational staffing. CV alignment requires the participant's real background, not AI-invented experience.

### Release Gates and Known Gaps

1. Participant substantially customizes and defends this AI draft, adds verified references, name and assessment-specific packaging.
2. Validate contracts, rule schemas and sample configurations against actual tool versions; inspect prototype tests independently.
3. Render and visually review Mermaid; create genuine PDF/SVG exports only after review. No export is presently claimed.
4. Execute Cypher fixtures, outbox/replay/duplicate tests, tenant isolation tests, concurrent decision tests and feature point-in-time tests.
5. Train/evaluate real models on authorized data; report confidence intervals, mature cohorts, recall and false-positive rate with denominators.
6. Benchmark 300 and 3000 TPS workloads with hot keys, mixed channels, failures and realistic data sizes. Record hardware, duration and traces.
7. Deploy security/observability stack in a sandbox; execute restore, DR and chaos drills with evidence and rollback approval.
8. Obtain legal/compliance scoping, provider prices, retention policy and production risk acceptance. No real payment authorization until all gates pass.
