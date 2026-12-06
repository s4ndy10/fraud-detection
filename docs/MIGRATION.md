# Microservices migration — working log

Current public entry point: **Ingestion** at http://127.0.0.1:8001. It owns
durable payment receipts and serves the console. The decision API is now internal,
owns authoritative decisions, calls gRPC scoring, and publishes via its outbox.
See Milestone 3 for the current submission/recovery behavior.

## Milestone 1: event delivery and graph extraction

Source: `463549C_Real_Time_Fraud_Detection_Microservices_Architecture.pdf`,
especially gradual migration (p. 4), events (pp. 30–31), and graph (pp. 33–34).

The first extraction establishes a real Kafka/Neo4j code path:

```text
Browser → decision-api → decision SQLite + transactional outbox
                                   ↓
                              outbox-relay
                                   ↓
                  shieldpay.transaction.scored.v1 (Kafka)
                                   ↓
                              graph-worker → Neo4j
Browser → decision-api /api/v1/graph → graph-api ──┘
```

### Why these boundaries?

- The decision API owns its SQLite database. Its outbox worker is a deployment
  component of that same owner; sharing that volume does not grant another
  domain service access.
- The graph API and worker belong to the graph service and exclusively own
  Neo4j. They never query the decision database.
- The browser retains its existing API contract. Graph reads are forwarded with
  a bounded three-second timeout and a service credential.
- HTTP is the transitional graph-read transport. Scoring now has a separate
  stateless gRPC deployment; cases, audit and analytics remain in the decision API.
  This is the first extraction, not the final 11-service architecture.

### Delivery and failure behavior

1. Decision, local case, audit entry and outbox event commit together.
2. Relay marks an event published only after Kafka acknowledges it.
3. Relay crashes can produce duplicates: delivery is **at least once**.
4. Graph uses unique transaction/card/device identities and MERGE relationships.
   Replaying an immutable decision does not increment transaction counts.
5. Consumer commits its offset after the graph transaction succeeds.
6. Kafka/Neo4j outages delay the graph; submissions can continue.
7. Graph API failure returns 503 rather than silently showing SQLite data.
8. Invalid events are sent to `shieldpay.graph.dead-letter.v1`. Source offsets
   advance only after Kafka acknowledges the DLQ record. Database outages
   retain the source offset for retry. DLQ records preserve source coordinates,
   error type, and base64-encoded original key/payload. A crash after publishing
   can duplicate DLQ records; `failure_id` identifies those duplicates.
   Automated lag/backlog alerts, schema registry and reconciliation are
   subsequent work. Worker containers currently have no readiness probes.

The version-1 event includes `event_id`, `event_type`, `schema_version`,
`occurred_at`, the validated transaction, and its decision. Events are keyed by
card token. Only immutable `transaction.scored` events are projected so far.
The UI view is bounded to 1,000 card/device pairs.

### Run the separate stack

Create `.env` (ignored by Git) with local credentials:

```dotenv
NEO4J_PASSWORD=replace-with-a-long-local-password
GRAPH_API_KEY=replace-with-a-random-service-key
FRAUD_API_KEY=replace-with-a-console-key
```

```sh
docker compose -f compose.microservices.yaml config --quiet
docker compose -f compose.microservices.yaml up --build -d
docker compose -f compose.microservices.yaml ps
```

Open http://127.0.0.1:8001 and enter `FRAUD_API_KEY` in the console. Run a
simulation, then reload the graph after a few seconds. The original prototype
can continue on port 8000.

This stack uses separate persistent named volumes for decisions, Kafka and
Neo4j. It starts with an empty decision database; existing prototype history is
not automatically imported or backfilled. Do not remove volumes to restart.
It is a single-machine learning topology, not an HA deployment.

### Verify with real infrastructure

```sh
docker compose -f compose.microservices.yaml exec -e FRAUD_API_KEY="$FRAUD_API_KEY" graph-api python -m services.smoke
```

Export `FRAUD_API_KEY` in your shell before this command (the same value as
`.env`). The smoke check submits a unique payment, waits up to 60 seconds for
the Kafka-derived graph, verifies submission idempotency, then replays the
projection twice to check Neo4j counts.

For a failure walkthrough, stop `outbox-relay`, submit a transaction, and
observe the decision appear before its graph node. Start `outbox-relay` again;
the graph should catch up from the persisted outbox. Repeat with `graph-worker`
to demonstrate Kafka buffering.

### Validation status

Automated local tests cover atomic rollback, duplicate submissions, failed and
unacknowledged Kafka delivery, recovery, and graph routing/outages. They use
producer doubles, not a running broker. The separate infrastructure smoke check
requires Docker access. After Docker group access was enabled, the real-stack
smoke check passed: API decision → Kafka → Neo4j → UI graph, idempotent
submission, and repeated Neo4j projection with a transaction count of one.
The relay outage walkthrough also passed: a decision was saved while the relay
was stopped, its graph node remained absent, and the persisted event reached
Neo4j after the relay restarted. Broker/database outages and full-stack
recovery remain to be tested.

### Next milestones

1. Run the real-stack smoke and outage walkthrough; add DLQ/replay and monitoring.
2. Extract risk orchestration and ingestion with gRPC contracts and service-owned
   persistence; move graph signals into scoring with explicit degraded policy.
3. Extract cases, audit and analytics consumers with owned stores and inboxes.
4. Extract reference/profile/rules/anomaly/notification services; implement the
   analyst → manager → director rule lifecycle, identity/RBAC, normalized FX,
   richer graph entities and configurable aggregation.
5. Validate failure/recovery paths and choose hosting for the multi-service stack.

### Bad-event isolation check

```sh
docker compose -f compose.microservices.yaml exec -T graph-api python -m services.dlq_smoke
```

This injects synthetic invalid and valid events into the same source partition.
It checks that the invalid bytes are retained in the DLQ and the following valid
event reaches Neo4j. It creates a graph-only synthetic test transaction.
DLQ records should be inspected and corrected before replay; automatic replay
would reintroduce the same invalid input.

Validation: the real Kafka/Neo4j bad-event isolation check passed after rebuilding
the stack. All 45 automated tests passed, including DLQ acknowledgement failure
and database-error retry behavior.

### Operations and corrected replay

The authenticated endpoint `GET /api/v1/operations/outbox` reports pending event
count and oldest-event age. `/metrics` exposes `fraud_outbox_pending` and
`fraud_outbox_oldest_pending_seconds` for a future monitoring collector.

Inspect Kafka backlog and retained DLQ offsets:

```sh
docker compose -f compose.microservices.yaml exec -T graph-api python -m services.operations status
docker compose -f compose.microservices.yaml exec -T graph-api python -m services.operations inspect --partition 0 --offset 0
```

Use a partition/offset actually listed by `status`. Inspection is read-only and
does not change the graph consumer's committed offsets. `retained_records` on
the DLQ is historical volume, not an unresolved-incident count.

Prepare a corrected version-1 `transaction.scored` JSON event, preserving the
original transaction identity where applicable, then run:

```sh
docker compose -f compose.microservices.yaml cp corrected-event.json graph-api:/tmp/corrected-event.json
docker compose -f compose.microservices.yaml exec -T graph-api python -m services.operations replay --partition 0 --offset 0 --corrected-file /tmp/corrected-event.json
```

Replay validates the correction, assigns a new event ID, and adds `replay_of`
with the source failure identity. It reports success only after Kafka
acknowledgement. It retains the DLQ evidence and does not rewind the consumer.
Replay repairs rejected events; it is not an update mechanism for decisions
already projected as immutable transactions. A durable resolution ledger,
operator identities and automatic alert delivery remain future work.

The live inspection/replay check passed with a synthetic correction reaching
Neo4j. The observed graph consumer backlog before replay was zero.

## Milestone 2: stateless scoring extraction

The Compose decision API now calls `risk-scoring:50051` over gRPC. The contract
is `services/risk.proto`, with generated Python bindings beside it. To regenerate:

```sh
.venv/bin/python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. services/risk.proto
```

The API gathers historical transactions, device-card identities, fraud-neighbor
count and rule versions. The risk service evaluates the existing engine and
returns its decision using a three-second deadline. The API persists that
decision and its outbox event. A failed scoring call returns 503 and rolls back;
retrying the same transaction ID is safe. There is no silent local fallback
when remote scoring is configured.

This is a compute boundary, not yet full risk-domain ownership: history, rules
and authoritative decision persistence remain API-owned. The SQLite write lock
is held through the bounded RPC to preserve existing serialization; replacing
this with scalable ingestion/risk ownership is still pending. Graph scoring
signals still come from SQLite. The protobuf contract temporarily carries JSON
domain structures to preserve the existing rule DSL.

Local Compose uses an internal plaintext gRPC connection with a service key
(currently the graph key reused through `RISK_API_KEY`); dedicated credentials,
mTLS and gRPC health probes remain deployment work.

All 50 automated tests passed, including real loopback gRPC scoring parity,
authentication rejection, timeout rollback and same-ID recovery.
The container pipeline smoke test passed with remote scoring enabled.
Stopping the scoring container produced HTTP 503 and no persisted decision
(lookup returned 404). Restarting it allowed the same transaction ID to succeed;
a further retry returned the existing result idempotently. Compose now checks
gRPC readiness and waits for scoring readiness before starting the decision API.

## Milestone 3: ingestion-owned receipts

```text
Browser / simulation → Ingestion → receipts.db (ingestion-data volume)
                           ↓ bounded HTTP, stable transaction ID
                      Decision API → gRPC scorer
                           ↓
                    fraud.db decision + outbox (decision-data volume)
                           ↓
                       Kafka → Graph worker → Neo4j
```

Ingestion and Decision do not access one another's databases. Ingestion stores
the accepted request before asking for a decision. It fixes missing event time
at receipt time so a delayed retry does not silently change transaction history.
Cached decision responses in receipts are copies; Decision remains authoritative.
Cases/rules/history still live with Decision until their later extraction.

### Simple response contract

- `200`: a persisted decision is available, in the existing UI response shape.
- `202`: receipt is durable, scoring is pending, and no approval is implied.
  The response includes transaction ID, `Location` status URL and `Retry-After: 5`.
- Same ID + same request: returns or resumes the existing receipt.
- Same ID + different request: `409`.
- Missing ID: ingestion creates one and returns it. If the client loses the
  entire response, it cannot recover that generated ID; callers requiring
  retry deduplication should supply their own stable transaction ID.

`GET /api/v1/receipts/{id}` reports pending/completed/rejected status and any
saved result. `GET /api/v1/receipts` lists recent receipts and status counts.
Both require the console API key. `/metrics` on ingestion reports pending
receipts; decision-specific metrics remain on the internal decision service.

### Recovery without a new queue

One small background loop checks up to 20 pending receipts every five seconds.
It calls the idempotent decision API with the original stored request. Pending
work persists across process/container restarts. Network failures, timeouts,
service-auth failures, 429 and 5xx remain pending; definitive input/conflict
errors are retained as rejected. A lost reply after the decision commits is
safe: retry retrieves the same decision and creates no extra outbox event.
No receipt database lock is held while waiting for the decision network call.

This uses the existing HTTP decision endpoint with a five-second timeout for
a small, understandable extraction; the PDF's complete internal gRPC contract
requirement remains open. There is no new broker topic just for synchronous
request/reply. Ingestion also forwards legacy read/rule/case routes so the
existing console keeps working. It is not a full security gateway.

### Demo

1. Open http://127.0.0.1:8001 and connect with `FRAUD_API_KEY`.
2. Run a normal simulation; open **Payment receipts** and click a decision.
3. Stop the decision API:
   `docker compose -f compose.microservices.yaml stop decision-api`
4. Submit a new payment. **Payment receipts** shows Pending.
5. Start the decision API:
   `docker compose -f compose.microservices.yaml start decision-api`
6. Wait a few seconds, then click the console's ↻ button. The receipt becomes
   Completed without resubmission.

Simulations pass through ingestion too. After the first pending result in a
batch, remaining requests are saved for background processing rather than
making the browser wait through repeated service timeouts.

The original decision history remains visible. Receipts are created for new
submissions only; existing prototype/decision history is not backfilled.

### Verified

- 56 automated tests pass: owned databases, concurrent duplicates, conflicts,
  input/auth checks, pending recovery, stable event time and lost-response retry.
- Live pipeline: ingestion → decision → gRPC scoring → Kafka → Neo4j.
- Live outage: 202 receipt while Decision stopped; receipt survives ingestion
  restart; automatic completion after Decision starts; same-ID retry is idempotent.
- Browser: authentication, receipt list, decision details and normal simulation
  pass without JavaScript errors.
