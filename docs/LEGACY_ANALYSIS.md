# Legacy Analysis and Migration

Source: PDF pp.18-19, fictional ShieldPay scenario. No actual Java/Oracle source, production database or transaction telemetry was supplied. The separate local FastAPI demonstration is not this historical Java monolith.

| Legacy area | Business capability | Pain / failure mode | Target boundary and migration evidence |
|---|---|---|---|
| Channel handlers in Tomcat | Transaction acceptance and normalization | Protocol changes force whole WAR deployment | Ingestion adapter; golden-message parity tests |
| 500+ Java switch rules | Fraud policy execution | Slow releases, no safe analyst governance | Rules; replay current policy before externalizing |
| 15-minute logistic scoring cron | Anomaly assessment | Nearly 15-minute unscored exposure, stale model | Anomaly; real-time shadow inference and mature-label evaluation |
| Oracle transaction tables | Transaction evidence | Shared write contention, single failure point | Ingestion ledger with reconciliation before ownership cutover |
| Customer history tables | Behavioral baseline | Reporting competes with feature reads | Profile projections with point-in-time validation |
| MCC/BIN/static lookup tables | Reference management | Undocumented changes and stale lists | Reference releases with source/approval metadata |
| Investigation tables/screens | Case investigation | Alerts lack response ownership | Cases with explicit assignment and deadlines |
| Ad hoc customer messaging | Communication | Duplicate/lost notifications, no delivery accountability | Notifications with operation IDs |
| Audit/report tables | Evidence and reporting | Privileged edits and slow analytical queries | Separate Audit and Analytics trust/read domains |
| No relationship capability | Ring detection | Shared infrastructure not visible | Graph projection; compare seeded ring expectations |
| Manual four-hour releases | Operational delivery | Large blast radius and expensive rollback | Staged pipelines and expand-contract migrations |

45 TB and three-second analytical queries are supplied scenario numbers. A monolith can scale horizontally by replicating the whole application; inefficient resource allocation, shared-state bottlenecks and release coupling are the relevant disadvantages. At only 28 average TPS, 11 services are justified as a target organizational design, not a prerequisite for computing fraud scores. A modular monolith is a reasonable first migration stage.

## External Interfaces

| External party | Direction and pattern | Trust / authority |
|---|---|---|
| Visa/Mastercard/RuPay/acquirer switch | Authorization requests in, decisions out; ISO8583 or network-specific adapter over secured network | Validate message origin and replay IDs; fraud platform does not settle funds |
| UPI/payment gateway | HTTPS or institution-specific adapter into normalized channel model | Separate channel semantics and issuer obligations |
| Core banking/card controls | Account status reads, freeze/block commands and acknowledgments | CBS owns balances/card state; signed receipts and independent reconciliation |
| Customer mobile application | Notifications out, authenticated step-up outcomes in via HTTPS | Client claims cannot assert successful bank authentication |
| Enrichment vendors | Minimal tokenized requests and signed responses over HTTPS | Contractual privacy, residency and outage controls |
| RBI/FIU reporting workflow | Approved report export via applicable institutional process | Compliance officer authorizes; no automatic filing in demo |
| Legacy monolith | Anti-corruption adapter and change-data feeds during coexistence | One authoritative writer per capability at each phase |

## Strangler Gates

1. Instrument legacy decisions; baseline volumes, false positives, missing labels and dependency latency. Fix backup and access issues before decomposition.
2. Copy authorized events into shadow analytics/graph. Reconcile daily counts and transaction IDs without influencing payment decisions.
3. Extract rule evaluation behind a contract; compare version-pinned decisions on representative historical data. Accept deviations only after risk review.
4. Add real-time model challenger; preserve existing decision authority while monitoring feature parity, latency and mature outcomes.
5. Move Risk authority for one low-exposure cohort, with mutually exclusive routing epochs and rollback. Do not dual-write two competing approvals.
6. Move cases/notifications then retire legacy functions only after reconciliation, retention migration and approved rollback expiry.

Rollback reroutes new requests to the prior authority after fencing; existing decision IDs remain authoritative and cannot be reinterpreted as new payments. Data migrations need checksums, counts, financial totals and exception queues. A successful HTTP response alone is not migration evidence.
