# ShieldPay: features and hands-on testing

## 1. What is built

ShieldPay is a working synthetic-payment fraud-analysis application:

```text
Browser console → FastAPI → validation → history + rules + statistical/device signals
                                         ↓
                       SQLite: decision, optional case, audit event
```

- `frontend/`: plain HTML, CSS and JavaScript; six screens, responsive layout,
  keyboard-accessible dialogs, loading states and error messages.
- `backend/app.py`: REST API, scenario generator, metrics, graph and frontend hosting.
- `backend/schemas.py`: transaction, rule and case validation.
- `backend/engine.py`: feature extraction, 20 initial rules and explainable scoring.
- `backend/storage.py`: SQLite transactions, rule versions and SHA-256 audit chain.
- `tests/`: backend and artifact checks; `scripts/browser_smoke.py`: browser workflow.
- `.github/workflows/ci.yaml`: repository CI configuration.
- `Dockerfile`, `compose.yaml`: single-process deployment with local persistent volume.
- `render.yaml`: free Render demo configuration.

The architecture documents, diagrams, API/event specifications, infrastructure
configs, deployment samples and presentation describe a larger proposed system.
Kafka, Redis, Neo4j, Kubernetes, gRPC and trained ML are not running components.
The app records recommended actions; it does not process money, send OTPs,
block real cards, or contact a bank.

## 2. Open the application

From the project root:

```sh
.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. Interactive API testing is at
<http://127.0.0.1:8000/docs>.

If `FRAUD_API_KEY` is configured, open **API connection**, enter it, and save.
In `/docs`, use **Authorize**. The console key is forgotten on page reload.
The native default database is `backend/data/fraud.db`; `FRAUD_DB_PATH`
overrides it. Native Uvicorn does not automatically read `.env`.

## 3. Scoring explained

Each transaction uses up to 30 days of earlier activity at its event timestamp.
Future transactions are excluded. Rules add weights; statistical and device
relationship contributions are added; the final score is capped at 1,000.

| Score | Action | Creates a case? |
| --- | --- | --- |
| 0–199 | Approve | No |
| 200–599 | Step-up | No |
| 600–799 | Review | Yes |
| 800–1,000 | Decline | Yes |

A matching rule with `block: true` forces decline regardless of score.
Scores are risk points, not measured probabilities of fraud.

### The 20 initial rules

| Category | Conditions and weights |
| --- | --- |
| Velocity (5) | 3 transactions/minute: 160; 5/5 minutes: 200; 10/hour: 180; 25/day: 160; hourly spend ≥₹100,000: 180 |
| Amount (3) | ≥₹25,000: 140; ≥₹100,000: 240; ≥₹500,000: 300 |
| Geography (3) | Outside IN: 100; new country for a known card: 120; country change within one hour: 240 |
| Merchant category (3) | Gambling `7995`: 200; quasi-cash `6051`: 160; cash MCC `6011` and ≥₹20,000: 140 |
| Watchlist (2) | `tok_watchlisted_demo` or `merchant_watchlist_demo`: 1,000 and forced decline |
| Behavior (2) | New merchant after ≥3 historical transactions: 80; UTC hour before 05:00 after ≥3 historical transactions: 80 |
| Device (2) | Device used by ≥3 cards: 200; new device after ≥3 historical transactions: 100 |

Counts/spend include the incoming transaction. Amount rules stack.

The **statistical baseline** starts after five historical payments for a card.
An amount substantially above its historical mean adds up to 180 points.
It uses a standard-deviation floor to avoid extreme results for constant histories.
It is not a trained ML model.

The **relationship signal** adds 40 points per additional card sharing a device,
plus 100 per other confirmed-fraud card on that device, capped at 220.
The separate shared-device rule can add another 200 points.

## 4. Test the scenario runner and dashboard

In **Overview**, select each scenario and click **Run simulation**.
These expected results assume the original rules; each run creates fresh
scenario-specific card/device identifiers.

| Scenario | Transactions added | What to inspect |
| --- | --- | --- |
| Normal spending | 3 | Low-value domestic payments approved |
| Velocity burst | 12 | Repeated same-card payments; count features and risk rise |
| High-value payment | 3 | ₹30,000, ₹150,000, ₹600,000; stacked amount/spend rules and a decline |
| Fraud ring | 8 | Different cards on one device, US/gambling activity; shared-device scores and review cases |

All four runs add **26 transactions**. Check total processed, INR total,
approval percentage, flagged count, decision donut, recent payments and activity
by UTC day. “Flagged” includes step-up, review and decline. Latency measures
scoring/write-lock wait, not full HTTP time or database commit.

Use **Refresh** to fetch current data. There is no live WebSocket feed or
automatic periodic refresh.

## 5. Submit and inspect a payment

Click **New transaction**, then fill:

| Field | Example |
| --- | --- |
| Card token | `tok_walkthrough_alpha` |
| Merchant | `merchant_walkthrough` |
| Amount | `500.00` |
| Currency | `INR` |
| MCC | `5411` |
| Channel | `POS` |
| Country | `IN` |
| Device | `device_walkthrough_alpha` |

With a fresh token/device and original rules, expect approval at score 0.
The detail dialog shows identifiers, score, action, contributing signals and
**Full recorded response** with features, matching rule versions, baseline and
scoring metadata.

Submit another payment using `tok_watchlisted_demo`: expect a forced decline
and a case. Use synthetic values only.

In **Transactions**, search by ID, card, merchant or device, change the decision
filter, and click **Inspect**. Search/filter cover only the latest 100 loaded
transactions, not the entire database.

## 6. Resolve investigation cases

Open **Case review** after high-value/fraud-ring scenarios:

1. Expand **Recorded case details** to inspect the payment and score.
2. Select **Escalate**, enter notes, then **Record decision**: status becomes escalated.
3. Resolve it with **Confirm fraud** or **False positive**, again with notes.
4. Verify the resolution and note appear, and the resolution form disappears.
5. Inspect the corresponding `case.decision` audit event.

Confirmed-fraud and false-positive resolutions are final; a conflicting later
update returns HTTP 409. Repeating the exact same final decision/notes succeeds.
Resolving a case does not rewrite the original payment's risk decision.

To test fraud-neighbor feedback, confirm a fraud-ring case as fraud, then submit
a new card on that case's device. Inspect `features.fraud_neighbors` and the
shared-device signal in the new payment's full response.

## 7. Create, edit, disable and version rules

Run scenario tests before custom rules, because new rules change future scores.
In **Detection rules**, create:

```json
{
  "name": "Walkthrough merchant review",
  "category": "amount",
  "enabled": true,
  "weight": 600,
  "block": false,
  "conditions": {
    "field": "merchant_id",
    "op": "eq",
    "value": "merchant_walkthrough_review"
  }
}
```

Submit ₹500 for that merchant with a fresh card and device. Expect score 600,
review, and a case. Then:

1. Click **Edit rule**, set `enabled` to `false`, and **Save new version**.
2. Click **Version history**: versions 1 and 2 should exist.
3. Submit another fresh-card/device payment to that merchant: expect approval.
4. Inspect the original payment: it still records the version-1 decision.

Conditions support nested `all`, `any`, `not`; operators are `eq`, `ne`, `gt`,
`gte`, `lt`, `lte`, `in`, `not_in`. Numeric comparisons require numeric fields;
unknown fields/operators are rejected. Conditions are limited to depth 8 and
100 nodes. Weights range from 0 to 1,000.

For concurrent-edit testing, open a rule for editing in two tabs. Save one,
then save the stale second editor: expect HTTP 409. The console supplies
`expected_version`; API callers must supply it to opt into that check.
There is no rule-delete endpoint; disable rules instead.

## 8. Audit trail and relationship graph

**Audit trail**

- Inspect events for initial rule seeding, scored transactions, case decisions,
  rule creation and updates.
- Click **Verify integrity**: expect a valid chain and checked-event count.
- Each record hashes its content and the previous record's hash. A recorded
  head also detects some tail deletions.
- This is tamper-evident local storage, not external immutable storage.
  Tampering tests already run against disposable databases in the test suite.

**Entity network**

- Run a fraud-ring scenario, then open this screen.
- Click card/device nodes or entity chips to see type, label and maximum recorded
  risk score. Hover over an edge for its transaction count.
- The graph models **cards and devices only**. It does not contain merchant
  nodes or automatically infer criminal organizations.
- The drawing shows the first 80 entities; all returned entities have chips.

## 9. Test API-only functionality

In `/docs`, expand an operation, choose **Try it out**, fill inputs and **Execute**.
Domain endpoints below are prefixed with `/api/v1`.

| Endpoint | Test |
| --- | --- |
| `POST /transactions` | Send the JSON below twice: second response has `idempotent: true`; changing its amount with the same ID returns 409 |
| `GET /transactions` | Try `limit=2&offset=0`, then `offset=2` |
| `GET /transactions/{id}/risk-score` | Retrieve the saved explanation; unknown ID returns 404 |
| `GET /cases` | Try `status=open`, `escalated`, `confirmed_fraud`, `false_positive`; supports limit/offset |
| `PUT /cases/{id}/decision` | Confirm/escalate/false-positive with nonblank notes |
| `GET /rules`, `POST /rules`, `PUT /rules/{id}` | List, create and update; stale `expected_version` returns 409 |
| `GET /rules/{id}/versions` | Confirm historical rule versions |
| `GET /dashboard/metrics` | Inspect totals, channels, decisions and daily timeline |
| `GET /graph` | Inspect complete card/device nodes and edge counts |
| `GET /audit`, `GET /audit/verify` | Browse paginated events and verify chain |
| `POST /simulate` | Run any of the four scenario names |
| `/healthz` (no API prefix) | Database connectivity, status and mode |
| `/metrics` (no API prefix) | Prometheus transaction count, flagged count and average latency |
| `/openapi.json` (no API prefix) | Machine-readable API schema |

Use a new ID for each new idempotency experiment:

```json
{
  "id": "walkthrough_idempotency_001",
  "card_token": "tok_api_walkthrough",
  "amount": 500,
  "currency": "INR",
  "merchant_id": "merchant_api",
  "mcc": "5411",
  "channel": "POS",
  "country": "IN",
  "device_id": "device_api_walkthrough"
}
```

Validation checks: negative amount, more than two decimal places, USD, invalid
channel, extra `pan`/`cvv` fields, or timestamp without timezone should return
422 and not persist a transaction. IDs are generated when omitted.

For a statistical anomaly experiment, send five ₹100 payments with one new card,
same merchant/device, and timestamps spaced one hour apart in the recent past.
Then send ₹10,000 at least two hours after the fifth, still at or before now.
Inspect the statistical signal and baseline sample count of five. Use `/docs`
because the UI form does not expose timestamps.

To check persistence locally, submit a payment, stop/restart Uvicorn using the
same database path, and inspect it again. This differs from free Render, whose
local database can disappear when the service sleeps.

## 10. Automated verification

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m compileall -q backend tests scripts
node --check frontend/app.js
```

The backend tests cover all decision thresholds, validation, idempotency under
concurrency, historical ordering, anomalies, graph signals, case finality,
rule versions, audit tampering, transaction rollback, auth and persistence.

Browser verification instructions are in [VALIDATION.md](VALIDATION.md).
Run browser checks against a new disposable database: the script expects zero
transactions and adds its own fixtures.

## 11. Current scope limits

There is no user signup/login, role management, CSV import/export, payment
gateway integration, model training pipeline, real notification delivery,
rule deletion, or UI pagination. Cases/rules/audit also load the API's default
100 records; their APIs provide pagination. The database is shared by everyone
using the same instance.

For publishing steps, see [DEPLOYMENT.md](DEPLOYMENT.md).
