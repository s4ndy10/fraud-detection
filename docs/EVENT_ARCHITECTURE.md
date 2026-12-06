# Events, Sagas and Read Models

Production design only. Local runtime has atomic SQLite operations, not Kafka consumers or distributed sagas. Machine-readable topology: [topics](../configs/kafka/topics.yaml), [Protobuf directory](../api-specs/).

## Delivery Contract

Every envelope carries event_id, schema_version, aggregate_id, aggregate_version, tenant_id, occurred_at, recorded_at, trace_id, causation_id and producer. Use opaque tokens, never PAN/CVV. Persist domain write and outbox in one local transaction; publish at least once; downstream inbox deduplicates event_id in the same transaction as its projection update. Commit consumer offsets after durable processing. A successful Kafka send is not proof of downstream processing.

Transaction topics require a tenant/card-token key to preserve per-card ordering. The sample's card_number_hash field must carry a tenant-scoped opaque pseudonym, never a raw PAN hash. Topic partition-count changes can change key placement: drain/repartition with a migration plan rather than silently expanding a stateful stream. The configuration uses 24 transaction partitions: 3,000 peak TPS / assumed 250 events/s per consumer * 2 headroom; validate hot-key skew. Production replication factor 3, min.insync.replicas 2, acks=all; development RF1 is not resilient. Consumer groups are independent per bounded context. Raw retention is 30 days, enriched and notifications 7 days, audit transport 30 days followed by retention-locked evidence archival under an approved schedule. Audit transport retention is not the legal evidence retention period.

Retry transient consumer errors three times with 100/500/2000-millisecond jittered backoff, matching the sample inventory. Poison messages go to a restricted DLQ with original event ID, source partition/offset, failure class and payload reference. Quarantine the affected ordered key until replay or explicit gap approval. Alert on any audit DLQ record. Replay is operator-authorized, audited and preserves event ID; do not skip an undecided payment and subsequently approve it from an incomplete history. Registry compatibility BACKWARD_TRANSITIVE for normal events and FULL_TRANSITIVE for audit envelopes; reserve removed Protobuf tags.

## Event Storming Catalog

Each semicolon-separated event below is a distinct domain event, 60 in total. The command initiates the aggregate transition; policies describe downstream reactions and read models identify consumers.

| Aggregate | Commands | Domain events (six per row) | Policy / read model |
| --- | --- | --- | --- |
| Transaction | Submit, Validate, Enrich, Reject | TransactionReceived; TransactionValidated; TransactionRejected; TransactionDeduplicated; TransactionEnriched; EnrichmentFailed | Normalize channel payload; build receipt/status read model; duplicate receipt must not score twice |
| RuleSet | Draft, Review, Approve, Activate, Retire | RuleDrafted; RuleReviewed; RuleApproved; RuleActivated; RuleDeprecated; RuleRetired | Distinct approver gates activation; rebuild compiled snapshot and rule inventory |
| RuleEvaluation | Evaluate, ShadowEvaluate, Expire | RuleEvaluationStarted; RuleMatched; RulePassed; RuleEvaluationTimedOut; ShadowRuleMatched; RuleEvaluationCompleted | Timeout marks signal missing, never zero risk; rule effectiveness projection |
| ModelRelease | Train, Validate, Approve, Deploy, Rollback | ModelTrained; ModelValidated; ModelApproved; ModelCanaryStarted; ModelPromoted; ModelRolledBack | Mature-label gates promotion; model registry and release read model |
| FeatureProfile | UpdateProfile, ComputeFeatures, DetectDrift | ProfileCreated; ProfileUpdated; FeaturesComputed; FeaturesExpired; FeatureFallbackUsed; DataDriftDetected | Retain snapshot version and watermark; feature freshness read model |
| GraphProjection | Link, Reconcile, Prune, Score | EntityRegistered; RelationshipObserved; GraphSignalComputed; GraphLagDetected; GraphReconciled; GraphEdgesArchived | Idempotent event application; graph freshness and relationship read models |
| RiskDecision | ComputeDecision, RequestChallenge, Reconcile | RiskDecisionCreated; TransactionApproved; AuthenticationRequested; ReviewRequested; TransactionDeclined; DecisionReconciled | Persist before response, publish notification/review requests; decision statistics |
| FraudCase | Open, Assign, Investigate, Resolve, Escalate | CaseOpened; CaseAssigned; InvestigationStarted; FraudConfirmed; FalsePositiveConfirmed; CaseEscalated | Fraud confirmation initiates card-control saga; case backlog and mature-label views |
| CardControlSaga | Freeze, Unfreeze, Block, Replace | CardFreezeRequested; CardFrozen; CardFreezeFailed; CardUnfrozen; CardPermanentlyBlocked; ReplacementRequested | External bank idempotency and status queries; containment status read model |
| Notification | Request, Deliver, Retry, Suppress | NotificationRequested; NotificationAccepted; NotificationDelivered; NotificationFailed; NotificationRetried; NotificationSuppressed | Provider acceptance is not delivery; template/locale resolution and delivery tracking |

Audit subscribes to these transitions and to privileged access/config changes, storing producer identity and evidence hashes. External payment networks submit transactions, bank systems execute card controls, customer apps complete challenges, and notification providers return delivery receipts. Diagram: [event storming](../diagrams/EVENT_STORMING.md).

## Sagas and Compensation

1. **Transaction:** persist receipt -> obtain versioned profile/reference -> parallel rules/ML/graph -> aggregate -> persist decision/outbox -> respond -> asynchronous notification. If a detection deadline expires, approved conservative policy yields step-up/review; if decision persistence fails, return unavailable, not approval. A committed decision is never deleted as compensation. Reconcile timed-out responses by transaction ID.
2. **Investigation:** alert -> idempotent case creation -> bank freeze -> assignment -> resolution. Freeze ambiguity triggers status lookup, not an unconditional second freeze. If assignment fails, leave card frozen and queue manual routing. False positive may unfreeze only if this saga owns the freeze and no newer fraud hold exists. A mistaken message gets a correction message; audit records remain.
3. **Blocking:** confirmed fraud -> permanent bank block -> replacement request -> notification -> profile update. A replacement failure retries that step; do not unblock a compromised card as rollback. Notification failure queues retry and escalation. External bank rejection creates manual remediation, not a fictitious success.

## CQRS Materialization

| View | Sources | Processing | Sink / freshness target |
| --- | --- | --- | --- |
| Decision statistics | RiskDecisionCreated | Deduplicate decision version; aggregate hour/channel/market; reverse superseded revisions | Timescale decision_hourly / 5 seconds |
| Geographic attempts | TransactionEnriched + decisions | Join by transaction ID and event time; aggregate region, never infer residence from IP | geo_hourly / 60 seconds |
| Rule effectiveness | RuleMatched + mature case labels | Join immutable rule version; count TP/FP/FN with labeled denominators | rule_daily / 24 hours after label arrival |
| Model performance | Prediction + mature labels | Score stored prediction, not re-run model; compute cohort precision/recall/F1/AUC | model_daily / 24 hours |
| Investigation backlog | Case events | Aggregate latest case version, priority, assignment and age | case_backlog / 5 seconds |

Kafka Streams state stores use changelogs; projection writes use inbox deduplication. Handle late labels by updating original cohorts. Rebuild into a new projection version, reconcile counts/checksums, then atomically switch read aliases. Measure freshness by producer watermark, not only consumer lag. FPR is FP/(FP+TN), not FP/all alerts. Do not publish metrics without denominator and label-maturity metadata.
