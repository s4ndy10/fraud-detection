# ShieldPay Architecture: Interview Guide

This document summarizes the key architectural concepts you should be able to explain in an interview about the ShieldPay fraud detection system.

## 1. System Overview

**What it does**: Real-time transaction scoring for fraud detection using rules, statistical anomalies, and graph relationships.

**Design constraint**: Synthetic data only - no real payment processing, customer messaging, or regulatory features.

## 2. Core Design Patterns

### Event Sourcing with Outbox Pattern

```
[API Request] → [SQLite: transaction + decision + outbox] → [Worker: publish to Kafka]
```

**Why this matters**: Atomic database writes ensure durability. The outbox table acts as a reliable queue between the database and Kafka. If Kafka is down, events wait in the outbox. If the app crashes after writing but before committing, the transaction is rolled back entirely.

**Key implementation**:
- Each scored transaction writes to `transactions`, creates an entry in `outbox`, and records an `audit` event
- A separate `outbox.py` worker reads unposted events and publishes them to Kafka
- The `operations/outbox` endpoint allows operators to inspect pending events

### Command Query Responsibility Segregation (CQRS)

**Write side** (commands):
- `POST /transactions` - Submit a payment for scoring
- `POST /transactions/simulate` - Run scenarios
- `PUT /cases/{id}/decision` - Update investigation status

**Read side** (queries):
- `GET /transactions`, `GET /cases`, `GET /rules`, `GET /audit` - List entities
- `GET /dashboard/metrics` - Aggregated statistics
- `GET /graph` - Entity relationships
- `GET /metrics` - Prometheus metrics

**Why this matters**: Separating these allows different optimization strategies. The dashboard aggregates data for reads, while writes are focused on consistency.

### Domain Ownership Boundaries

Each microservice owns its data:
- **Ingestion** owns transaction receipts (SQLite)
- **Risk** owns decisions and the outbox
- **Rules** owns versioned policy
- **Graph** owns Neo4j relationships
- **Audit** owns hash-chain evidence

**Why this matters**: Prevents cross-service database joins. Each service makes independent calls, enabling independent scaling and deployment.

## 3. Scoring Engine

### Decision Bands (PDF p. 9)

| Score | Action | Case? |
|-------|--------|-------|
| 0-199 | Approve | No |
| 200-599 | Step-up | No |
| 600-799 | Review | Yes |
| 800-1000 | Decline | Yes |

**Key insight**: Score is 0-1000 risk points, not a probability. The bands are policy thresholds that can be adjusted independently.

### Signal Sources

1. **Rules** (20 seeded rules, weight 0-1000)
   - Velocity, amount, geo, MCC, watchlist, behavioral, device categories
   - Some rules have `block: true` which forces decline regardless of score

2. **Statistical Deviation** (max 180 points)
   - Z-score of amount vs historical mean
   - Activates after ≥5 historical transactions for a card
   - Floor prevents extreme results for constant histories

3. **Graph Relationships** (max 220 points)
   - Device shared by multiple cards (up to 40 per additional card)
   - Confirmed-fraud cards on same device (100 per neighbor)

**Why this matters**: Shows how to combine heterogeneous signals (hard rules, soft statistics, network analysis) into a single score.

### Rule DSL

```json
{
  "name": "Country change within one hour",
  "category": "geo",
  "weight": 240,
  "conditions": {
    "all": [
      {"field": "country_changed", "op": "eq", "value": true},
      {"field": "minutes_since_previous", "op": "lt", "value": 60}
    ]
  }
}
```

**Operators**: eq, ne, gt, gte, lt, lte, in, not_in
**Nesting**: Limited to depth 8, max 100 nodes (prevents DoS)

## 4. Idempotency

```python
# Same ID + same content → same decision, no new case
# Same ID + different content → 409 Conflict
```

**Why this matters**: Network retries and duplicate submissions must be safe. The system detects exact duplicates but rejects conflicting payloads.

## 5. Hash-Chain Audit

```python
previous_hash = last_record["hash"] if last_record else "0" * 64
record["hash"] = sha256(canonical(record))
```

**Why this matters**: Detects any modification to the audit trail. Not cryptographically secure against an admin with DB access, but sufficient for local tamper evidence.

## 6. Graph Service (Neo4j)

**Event projection**: When a transaction is scored, an event is published to Kafka. The graph service consumes this and creates nodes/relationships:

```cypher
MERGE (t:Transaction {id: $id})
MERGE (c:Card {id: $card})
MERGE (d:Device {id: $device})
MERGE (c)-[:MADE]->(t)
MERGE (t)-[:USED]->(d)
```

**Why this matters**: Shows how to build a real-time graph from streaming events without blocking the scoring service.

## 7. Observability

### Metrics (Prometheus format)

```
fraud_transactions_total <count>
fraud_flagged_transactions_total <count>
fraud_average_latency_ms <ms>
fraud_outbox_pending <count>
```

### Health Checks

- `/healthz` - Database connectivity, storage type, mode (local_prototype vs graph_microservice)
- `/operations/outbox` - Pending events, oldest pending timestamp

### Logging

Structured logging with transaction IDs:
```
INFO  Transaction scored tx_id=sim_a1b2c3c score=450 action=review case_id=case_f4d3e2
```

## 8. Microservices Boundaries (Production Design)

| Service | Owns | API |
|---------|------|-----|
| Ingestion | Receipts | Submit, status, reconcile |
| Risk | Decisions, outbox | Score RPC |
| Rules | Versioned policy | Evaluate RPC |
| Anomaly | Model versions, predictions | Score RPC |
| Graph | Neo4j relationships | Graph API |
| Cases | Investigations | Cases REST |
| Notifications | Delivery attempts | RequestDelivery RPC |
| Audit | Evidence, integrity | QueryEvidence |
| Profile | Behavior features | GetProfile RPC |
| Reference | MCC, watchlist, FX | GetReference |
| Analytics | CQRS projections | Metrics API |

**Why this matters**: Shows understanding of bounded contexts in Domain-Driven Design.

## 9. Interview Talking Points

### When discussing the prototype vs production design:

> "I chose a monolith for the local prototype because it demonstrates all the patterns without needing a full Kubernetes deployment. The code is structured so that extracting services would be mechanical - each component already has clear ownership boundaries."

### When discussing scoring:

> "The scoring combines three types of signals: deterministic rules (e.g., watchlisted cards), statistical anomalies (z-score deviation), and graph relationships (shared devices). The 0-1000 scale with bands allows policy to be adjusted independently of the signal generation."

### When discussing reliability:

> "The outbox pattern ensures that a scoring decision is never lost. Events are written atomically with the decision, and a separate relay worker publishes them. If Kafka is unavailable, events wait in the outbox. If the app crashes after writing but before committing, the transaction rolls back entirely."

### When discussing data safety:

> "The hash-chain audit provides tamper evidence by cryptographically linking each record to the previous one. This is sufficient for a local prototype - production would need externally anchored checkpoints and retention-locked storage."

## 10. Key Files to Reference

- `backend/engine.py` - Scoring logic, rules, signals
- `backend/storage.py` - SQLite schema, audit chain
- `backend/app.py` - REST API, metrics, health
- `services/risk.py` - gRPC scoring service
- `services/graph.py` - Neo4j projection worker
- `services/outbox.py` - Kafka relay worker
- `services/ingestion.py` - Receipt-based submission

## 11. What's NOT Implemented (Good for Interview Discussion)

- **RBAC/Authentication**: Uses simple API key for demo purposes
- **Trained ML model**: Uses statistical baseline (z-score)
- **Real OTP/Notifications**: Decisions are recommendations only
- **Currency conversion**: INR only, no FX normalization
- **Backup/DR**: Single database, no replication
- **Rate limiting**: No gateway-level limiting

**Explain**: "These are intentionally deferred because they're infrastructure concerns that would add operational complexity without changing the core fraud detection patterns I'm demonstrating."