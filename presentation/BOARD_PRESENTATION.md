# ShieldPay Board Presentation

Draft speaker outline, 15 minutes total. Not an exported slide deck or independently reviewed submission.

## 1. Decision Requested (1 minute)

Authorize a gated architecture-validation phase, not production payment processing. The fictional business faces INR53 crore quarterly fraud loss and a batch-scoring blind spot. Explain the difference between scenario inputs and measured results.

## 2. Current State (1 minute)

Hard-coded rules, shared database contention, 15-minute ML batch and manual releases create coupled failure domains. Show legacy capability mapping. Strangler migration keeps the bank authoritative throughout.

## 3. Boundaries (2 minutes)

Show C4 context/container diagrams. Eleven service owners, independent data, versioned interfaces. Synchronous critical decision path; asynchronous outbox for cases, notification, evidence and projections. Local demo remains one FastAPI process.

## 4. Demonstration (2 minutes)

Run normal and fraud-ring synthetic scenarios. Inspect score contributions, resolve a case and verify the audit chain. State that statistical heuristics are not trained ML and synthetic results do not establish production recall.

## 5. Detection Strategy (2 minutes)

Rules cover known patterns; trained-model design covers statistical generalization; graph design covers shared infrastructure. Discuss point-in-time features, model/version provenance, conservative missing-signal policy and delayed labels. Thresholds balance friction and risk, not just detection count.

## 6. Reliability (2 minutes)

Explain durable receipts, unknown outcomes, idempotency and outbox/inbox dedup. Show 100ms internal budget as an allocation, not measured p99. Present five staging chaos tests and Mumbai/Hyderabad recovery targets. No claim of zero loss without evidence.

## 7. Security and Evidence (2 minutes)

Tokenization, workload mTLS plus authorization, independent retention-locked evidence and role separation. Demonstrate why a locally valid chain can still be rewritten by a privileged attacker. Compliance and residency require professional scoping.

## 8. Economics (1 minute)

Planning estimate $15111.36/month, about $0.000210/transaction at 72m monthly transactions. Assumptions exclude engineering and vendor feeds. Business savings require mature-label validation and friction estimates.

## 9. Risks and Next Gates (2 minutes)

Outstanding: human customization, diagram/PDF exports, deployed service integration, real model evaluation, security assessment, load/restore/DR drills and operating ownership. Ask the simulated board to approve bounded validation milestones with acceptance evidence rather than a claimed completed production platform.
