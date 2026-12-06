# Detection Engineering

## Implemented Boundary

The prototype seeds 20 rules: five velocity, three amount, three geographic, three MCC, two watchlist, two behavioral and two device. See `backend/engine.py`. Rule input uses `conditions` with all/any/not and field/op/value leaves, maximum depth 8 and 100 nodes. Comparisons are eq/ne/gt/gte/lt/lte/in/not_in; no regex, arbitrary code, or unlimited recursion. Its temporal features are predefined per-card counts and spend; arbitrary entity-scoped temporal expressions remain design-only.

Rule contributions plus capped statistical deviation (180) and shared-device score (220) are added and capped at 1000. This is **not** a normalized three-engine probability ensemble. Rule block overrides decline regardless of numeric score. Thresholds 200/600/800 select step_up/review/decline. Stored decisions retain features, matched rule versions and contributions. Existing decisions are not rescored after rule edits. Updates archive old versions; the prototype does not implement approval roles or shadow testing.

## Production Rule Governance

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Review: analyst submits
    Review --> Draft: manager rejects
    Review --> Approved: distinct director approves
    Approved --> Active: signed snapshot deployed
    Active --> Deprecated: replacement activated
    Deprecated --> Retired: retention policy permits
    Retired --> [*]
```

Separate maker/checker principals; approval includes content digest, simulated performance and justification. Validate types, field allowlist, budget and expiry before compiling. Activate one immutable rule-set pointer atomically; in-flight decisions keep the captured version. Rollback activates an earlier approved snapshot as a new audited deployment. Priorities allow short-circuiting only for terminal actions; log skipped rules explicitly. Chained rules must form an acyclic dependency graph.

Backtest on 30 days of point-in-time features with a disjoint labeled evaluation cohort. Report evaluated count, flagged count, TP, FP, FN, TN, recall, FPR, amounts, inference latency and confidence intervals. Annualized loss avoidance and friction are scenarios, not causal savings. Seven-day shadow receives identical features but cannot affect payments; wait for mature labels before promotion. Monitor triggers by version, timeout rate and analyst reversals. Avoid measuring recall only on flagged cases, which excludes false negatives.

## Models and Feature Store

Production training: authorized historical data -> time/group split -> feature generation -> logistic baseline/boosted tree -> calibration and holdout evaluation -> registry -> signed artifact -> staging parity tests -> 5% canary -> 25/50/100% after gates. Record artifact hash, dataset lineage, features, validation metrics, model owner and independent approval. Warm ONNX models at readiness. Enforce p99 inference <10ms as a target measured after feature retrieval; a high-cardinality request label must never become a Prometheus dimension.

Batch features (30/60/90-day spend, usual merchants/hours) live in Profile PostgreSQL, refreshed daily and versioned into Redis. Streaming features (counts over 1/5/10/30/60 minutes, rolling spend, recent devices) use event-time windows, late-event policy and TTL >= window + allowed lateness. Use `tenant:card:feature_version` keys, separate cache and rate-limit pools, and no eviction for critical counters without an explicit fallback. Training must reconstruct the same features as available at decision time; future chargeback labels cannot enter inputs.

Hourly PSI uses training-reference bins and smoothing epsilon: sum((actual-reference)*ln(actual/reference)); alert above 0.25 only after minimum sample checks. Prediction KS testing reports statistic, sample sizes and multiple-testing control, not p-value alone. Drift requests investigation/retraining, not automatic promotion. Champion/challenger predictions carry model version and cohort; compare mature-label performance for at least seven days of traffic plus label delay. No real trained model or measured accuracy is shipped.

## Fallback Policy

Rules unavailable: no auto-approval; review/unavailable depending on bank contract. ML unavailable: use rules and stricter approval ceiling. Graph unavailable/stale: add explicit safety margin and record missing signal. Profile unavailable: population defaults plus missing-feature indicator, never silently substitute zero risk. Reference watchlist cache beyond approved TTL: fail to review. Risk/decision database unavailable: return unavailable, no fabricated decision. Case/notification/analytics unavailable: retain durable outbox and alert on age. Audit archival unavailable: retain durable evidence outbox; stop new approvals when the evidence retention buffer reaches its approved bound. Each fallback is versioned, visible and subject to risk-owner approval.
