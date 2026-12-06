# Case Study Responses

These are proposed controls inspired by the PDF, not claims of recreating the historical incidents or having prevented them.

## Target: Detection Must Lead to Action

Group security events by tenant, store_id, malware_signature_hash and one-hour event-time window. Count **distinct** terminal IDs so repeated alerts do not inflate impact. Create one idempotent incident per correlation key; merge incidents sharing signature into a campaign. Page P1 when campaign affects >3 distinct stores or >50 distinct terminals. A trusted containment controller disables only confirmed compromised terminal integration identities; alternative payment channels remain subject to fraud checks. Retain evidence, require authorized unquarantine and notify operations of blocked terminals. No terminal-security event ingestion or containment controller is implemented locally.

## Cosmos: Independent Authorization Integrity

Partition ATM transaction stream by tenant/card token; maintain distinct countries in a 60-minute event-time window. More than two countries triggers P1 containment review. Cross-check switch authorizations with independently authenticated core-banking receipts using transaction ID, amount, currency and authorization status; a missing/mismatched receipt after 30 seconds produces an incident, not an assumed settlement. SWIFT transfer profile compares amount/destination/frequency against a bank-specific 12-month baseline, with >3 standard deviations as a heuristic plus robust alternatives for skew. External switch, core banking and SWIFT adapters are design-only.

## Netflix: Bounded Failure

Use bulkheads, deadline propagation, outlier detection, bounded retries and tested fallback per detection layer. Circuit half-open probes validate recovery; retries must not exceed the original deadline. Cache failure or missing model is not a zero-risk prediction. See Operations for five staging chaos experiments; the prototype does not expose production chaos controls.

## Wirecard: Independently Verifiable Evidence

Separate operational and evidence authority. Audit writes capture decisions, rule/model changes, configuration approvals and privileged reads. Index query by token/time range, rule author, model version and approver; evidence lookup returns signed manifests and inclusion/checkpoint verification material. Require independently anchored checkpoints, retention locks, dual control and reconciliation of expected source-event counts. A valid hash chain alone cannot establish that omitted events or fabricated underlying business facts are true. Local chain verification demonstrates integrity checks only, not protection from a privileged database owner.
