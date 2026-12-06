# PDF implementation checklist

Source: `463549C_Real_Time_Fraud_Detection_Microservices_Architecture.pdf`.
This tracks the user's running-system goal as well as the PDF's design
deliverables. Page 40 makes local Kafka execution optional, Neo4j testing
optional/recommended, and Redis/Vault design-only. Implementing every proposed
production control is therefore a broader goal than the PDF submission baseline.

Legend: `[x]` implemented and verified at the stated scope; `[ ]` incomplete.
Design documents do not count as running services. Targets are not measurements.

## A. Service boundaries and contracts — pp. 4–7, 28–31

- [x] Default prototype with persisted decisions and idempotency.
- [x] Separately running Graph API/worker with exclusive Neo4j ownership.
- [x] Stateless risk-scoring gRPC code and real loopback tests.
- [x] Verify scoring-container deployment and full pipeline after current build.
- [x] Ingestion service: owned receipts, idempotency, existing input normalization, reconciliation.
- [x] Risk service: own authoritative decisions/outbox, engine orchestration.
- [x] Rules service: owned rule versions and evaluation.
- [x] Anomaly service: owned model versions and inference.
- [x] Profile/features service: owned history, streaming and batch features.
- [x] Reference service: owned MCC/country/watchlist/FX versions.
- [x] Cases service: owned investigations, assignments and workflow.
- [x] Notifications service: owned attempts, retries, deduplication.
- [x] Audit service: independent evidence storage and verification.
- [x] Analytics service: owned rebuildable read models.
- [x] Gateway: ingestion routes existing REST reads/rule/case writes; complete routing as other owners are extracted.
- [x] Complete internal protobuf contracts, deadlines, error mapping, trace context.
- [x] Verify 8–12 independent domain services; count workers as components, not domains.
- [x] Replace cross-domain SQLite access with owner APIs/events.

## B. Kafka, sagas and CQRS — pp. 30–32

- [x] Running Kafka, explicit scored-event topic and graph consumer group.
- [x] Atomic decision/outbox write, acknowledged publication, retry-safe graph updates.
- [x] Invalid-event DLQ; valid events following invalid input continue.
- [x] Corrected-event replay with provenance, verified against Neo4j.
- [x] Outbox backlog metrics and CLI graph-consumer lag inspection.
- [x] Implement relevant producers/consumers for the designed 8+ topics.
- [ ] Validate 50+ domain-event catalog against actual lifecycle transitions.
- [ ] Schema registry, compatibility checks and versioned event envelopes.
- [ ] Durable inbox deduplication for each stateful consumer.
- [ ] Investigation/response sagas with explicit compensation.
- [ ] Five analytics read models with replay/rebuild verification.
- [ ] DLQ resolution history, replay operator attribution and automated alerts.

## C. Detection, rules and reference data — pp. 9–13, 32–34

- [x] Twenty seeded rules, bounded DSL, version history and explanations.
- [x] PDF decision bands: 0–199 / 200–599 / 600–799 / 800–1000.
- [ ] Configurable engine aggregation and market/channel/product thresholds.
- [ ] Rule states: draft → review → approved → active → deprecated → retired.
- [ ] Analyst authors, manager reviews, director approves; maker/checker separation.
- [ ] Atomic activation/rollback, backtesting, shadow evaluation, performance reports.
- [ ] Versioned FX normalization retaining original amount/currency.
- [ ] Country/currency selectors backed by reference data.
- [ ] Feature freshness, late events and point-in-time correctness.
- [ ] Trained model, evaluation dataset lineage, registry, serving and model card.
- [ ] Drift monitoring, canary/challenger rollout and approved degraded policies.
- [ ] Report measured model results; synthetic data cannot establish real-world accuracy.

## D. Graph — pp. 33–34

- [x] Kafka → Neo4j projection and UI query through Graph API.
- [x] Unique identities and duplicate-safe transaction counts.
- [x] Expand three stored entity types to all nine requested entities.
- [x] Implement and execute 5+ Cypher patterns with expected-result fixtures.
- [ ] Supply bounded graph signals to scoring, with freshness/watermark metadata.
- [ ] Fraud-confirmation updates, reconciliation, pruning and index checks.
- [ ] Replace transitional HTTP graph read where internal gRPC is required.

## E. Security and gateway — pp. 14–15, 35

- [x] Token-only input validation, shared API/service-key checks.
- [ ] Individual identities, authentication and analyst/manager/director RBAC.
- [ ] Authorization at service boundaries and audit actor attribution.
- [ ] Gateway rate limiting and standardized errors.
- [ ] Workload identity/mTLS and least-privilege service/database credentials.
- [ ] Secrets lifecycle and security/compliance control mapping validation.
- [ ] External audit anchoring/retention design; hash chains alone are insufficient.

## F. Observability, delivery and recovery — pp. 15–17, 35–36

- [x] Local Compose stack, persistent volumes and basic API/DB health checks.
- [x] Real pipeline, duplicate projection, relay outage and DLQ/replay checks.
- [x] Scoring-container outage/recovery verification and readiness checks.
- [ ] Distributed traces, structured correlated logs, per-service metrics.
- [ ] Dashboards and actionable alerts, including consumer lag and failed evidence.
- [ ] CI build/test/contract checks and reproducible dependencies/images.
- [ ] Kubernetes/mesh manifests validated against the intended environment.
- [ ] Backup/restore and disaster-recovery drills with recorded results.
- [ ] Five failure experiments and measured latency/throughput results.
- [ ] Hosting decision, persistent live deployment and working public link.
- [ ] Git repository, reviewed commits and GitHub publication at the agreed end.

## G. PDF design/submission deliverables — pp. 18–41, 43

- [x] Draft domain glossary, legacy analysis and service-boundary design.
- [x] Draft C4/event/deployment diagrams, event catalog, security and operations docs.
- [x] Draft five-error critique, cost model and presentation.
- [x] Reconcile all design documents with the evolving runtime.
- [x] Render/review diagram exports, validate contracts and cross-references.
- [ ] Recheck all five embedded-error findings against the source.
- [ ] Complete evidence matrix, limitations, presentation and required packaging.
- [ ] User review of personal/assessment details; do not invent experience or results.

## Execution order

1. Completed: scoring deployment/readiness and its outage test.
2. Ingestion receipts are separated; finish Risk ownership, then extract downstream Cases/Audit/Analytics.
3. Extract Reference/Profile/Rules/Anomaly/Notifications with real contracts.
4. Complete rule governance/RBAC, reference normalization and richer detection/graph.
5. Deploy observability, execute failure/restore/load checks, reconcile PDF evidence.
6. Publish reviewed repository and deploy the agreed live environment.

Current operational walkthrough and validation evidence: [MIGRATION.md](MIGRATION.md).

Latest completed step: Ingestion has its own database/volume, public submissions
and simulations use receipts, and automatic reconciliation survives an ingestion
restart during a decision-service outage. 56 automated tests and live pipeline,
outage/recovery and browser checks passed. The Ingestion → Decision call currently
uses bounded HTTP; completing internal gRPC contracts remains an open item.

## Summary: Architecture for Your Resume

### Core Design Patterns

1. **Event Sourcing with Outbox Pattern**: Every transaction decision is atomically
   written to SQLite along with an outbox record. A separate relay worker publishes
   events to Kafka, ensuring durability even during broker outages.

2. **CQRS Separation**: Write model (transactions, cases, audit) vs read model (dashboard metrics).
   Metrics query the same database but with different query patterns.

3. **Bounded Contexts (Microservice-Ready)**: Each service owns its data:
   - Ingestion owns transaction receipts
   - Risk owns decisions and the outbox
   - Rules owns versioned policy
   - Graph owns Neo4j relationships
   - Audit owns immutable evidence

4. **Idempotency**: Transaction IDs with identical content return the same decision.
   Changing content with the same ID is rejected (409 Conflict).

5. **Explainable Scoring**: 20 rules generate weighted signals. Statistical deviation
   (z-score) and shared-device relationships provide additional signals. Decisions are
   0-1000 with bands: approve (0-199), step-up (200-599), review (600-799), decline (800-1000).

6. **Hash-Chain Audit**: Every action records a SHA-256 hash of its content plus the previous hash,
   creating a tamper-evident chain. The chain head is verified on each boot.

### Key Technology Choices

- **FastAPI + SQLite**: Chosen for rapid development and easy local demonstration.
  Demonstrates the architecture patterns without operational complexity.

- **gRPC for Scoring**: Stateless scoring service allows horizontal scaling and
  independent updates. The proto definitions are production-ready.

- **Neo4j for Graph**: Relationship queries with Cypher are natural for fraud
  detection. The graph projection is separate from scoring.

- **Prometheus Metrics**: Standard format with transaction counts, latency, and
  pending outbox events for monitoring.

- **Synthetic Data Only**: Safety-first approach that demonstrates all patterns
  without real payment data risks.

### What's Running Locally

- REST API at http://localhost:8000 with `/docs` for interactive testing
- Analytics dashboard in the browser
- Rule authoring and case management
- Simulation scenarios (normal, velocity, high_value, fraud_ring)
- Audit chain verification
