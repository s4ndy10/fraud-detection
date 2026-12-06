# Domain Glossary

52 terms; design vocabulary rather than claims of implemented capabilities.

| # | Term | Definition |
|---|---|---|
| 1 | PAN | Primary Account Number identifying a payment card account; sensitive cardholder data. |
| 2 | BIN/IIN | Issuer identifier prefix used for routing and product metadata; prefix length varies. |
| 3 | MCC | Merchant Category Code describing a merchant's business category. |
| 4 | CP | Card-present transaction involving a physical payment credential. |
| 5 | CNP | Card-not-present transaction, such as an online purchase. |
| 6 | EMV | Chip payment standards that support transaction-specific authentication. |
| 7 | Tokenization | Replacing a sensitive identifier with a scoped surrogate managed by a token authority. |
| 8 | AFA | Additional Factor of Authentication beyond the initial credential. |
| 9 | OTP | One-time password; not safe to store in fraud logs. |
| 10 | UPI | India's Unified Payments Interface for account-to-account payments. |
| 11 | Chargeback | Dispute process that can reverse a card payment under network rules. |
| 12 | Friendly fraud | Disputing an otherwise legitimate transaction dishonestly; not every dispute is fraud. |
| 13 | Account takeover | Unauthorized control of an existing customer's account. |
| 14 | Synthetic identity | Fabricated identity assembled from real and/or invented attributes. |
| 15 | SIM swap | Unauthorized transfer of mobile service that can intercept authentication messages. |
| 16 | Enumeration attack | Repeated credential variations used to discover valid payment details. |
| 17 | Money mule | Account or person used to move illicit funds. |
| 18 | Triangulation fraud | Fraud involving a seller, unsuspecting buyer and purchases funded with stolen credentials. |
| 19 | Velocity rule | Condition based on counts or sums within a time window. |
| 20 | Impossible travel | Incompatible geographies and elapsed time, subject to location uncertainty. |
| 21 | Device fingerprint | Derived device signature that can be unstable or spoofed. |
| 22 | Watchlist | Versioned list of entities requiring defined screening actions. |
| 23 | False positive | Legitimate transaction incorrectly classified as suspicious under a specified label policy. |
| 24 | False-positive rate | FP/(FP+TN), measured on labeled legitimate transactions, not all alerts. |
| 25 | Recall/detection rate | TP/(TP+FN), the fraction of labeled fraud detected. |
| 26 | Precision | TP/(TP+FP), the fraction of positive predictions that are true fraud. |
| 27 | PR-AUC | Area under the precision-recall curve; useful for imbalanced labels. |
| 28 | ROC-AUC | Ranking metric integrating true-positive versus false-positive rates across thresholds. |
| 29 | Calibration | Agreement between predicted probabilities and observed outcome frequencies. |
| 30 | Label maturity | Elapsed period needed for disputes and investigations to yield sufficiently complete outcomes. |
| 31 | Feature store | Versioned feature definitions and offline/online data access with freshness semantics. |
| 32 | Data drift | Change in input distribution, not necessarily deterioration in detection. |
| 33 | Concept drift | Change in the relationship between inputs and fraud outcomes. |
| 34 | PSI | Population Stability Index comparing binned reference and current distributions. |
| 35 | SHAP | Attribution technique describing contributions relative to a model/background baseline. |
| 36 | Bounded context | Domain boundary within which a specific model and vocabulary are consistent. |
| 37 | Aggregate | Consistency boundary enforcing local business invariants. |
| 38 | Command | Request to perform an action that may be rejected. |
| 39 | Domain event | Past-tense fact accepted by the owning domain. |
| 40 | Outbox | Records domain updates and pending publication in one local database transaction. |
| 41 | Idempotency | Repeated processing has the same business effect as one successful operation. |
| 42 | Saga | Durable coordination of local transactions with business compensations. |
| 43 | CQRS | Separate models for state-changing commands and read projections. |
| 44 | Watermark | Progress marker describing event-time completeness of a stream or projection. |
| 45 | DLQ | Quarantined failed messages with error context and controlled replay. |
| 46 | Circuit breaker | Temporary suppression of calls to an unhealthy dependency. |
| 47 | Bulkhead | Resource partition preventing one workload from exhausting all capacity. |
| 48 | SLO | Internal measurable service objective, unlike a negotiated contractual SLA. |
| 49 | RPO | Maximum targeted recoverable data-loss interval after a disaster. |
| 50 | RTO | Maximum targeted interval to restore the defined service capability. |
| 51 | Hash chain | Sequential integrity construction linking each record to its predecessor. |
| 52 | Merkle tree | Tree of hashes supporting efficient inclusion proofs against an authenticated root. |
