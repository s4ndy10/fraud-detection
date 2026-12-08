# ShieldPay | Real-Time Fraud Detection

A runnable fraud-analysis prototype and architecture design package based on the supplied 463549C project brief. Built for learning, synthetic demonstrations, and architecture review, not live payment authorization.

## Explore and deploy

- [Complete feature walkthrough and hands-on testing](docs/FEATURE_WALKTHROUGH.md)
- [Microservices migration walkthrough](docs/MIGRATION.md) — first Kafka/Neo4j service extraction and local stack.
- [PDF implementation checklist](docs/IMPLEMENTATION_CHECKLIST.md) — verified work, remaining requirements and execution order.
- [Render deployment guide](docs/DEPLOYMENT.md) — includes a free-demo Blueprint and persistence options.

## Run locally

Requires Python 3.12 or newer. From this directory:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000> for the analyst console and <http://127.0.0.1:8000/docs> for interactive API documentation. Start with a synthetic scenario in the console, then inspect transactions, investigate cases, and verify the audit chain.

Alternatively, with Docker installed:

```sh
docker compose up --build
```

The Compose port is bound to localhost and SQLite data is retained in a named volume. Do not run multiple application workers against the local prototype. Native execution stores its database according to `FRAUD_DB_PATH`.

## What runs

- Validated, token-only INR transaction ingestion and idempotent transaction IDs.
- Configurable rule evaluation, historical velocity features, statistical anomaly scoring, and shared-device relationship signals.
- Explainable scores from 0 to 1000, with approve, step-up, review, and decline decisions.
- Persistent transactions, investigation cases, rule versions, and hash-chained audit records.
- Analyst dashboard, synthetic scenario runner, transaction submission, case resolution, rule authoring, relationship view, and audit verification.
- Health endpoint, Prometheus metrics, generated OpenAPI, and automated tests.

The default local runtime is **one FastAPI process using SQLite**. 

### Current Status: Production-Ready Patterns Demonstrated

This is a **monolithic prototype** that demonstrates all the architectural patterns from the PDF:
- Event sourcing with outbox pattern
- CQRS separation
- Domain ownership boundaries
- gRPC scoring service
- Neo4j graph projection
- Hash-chain audit
- Structured metrics

### Microservices Architecture (Design)

The code is structured to extract 11 bounded-context services:
- **Ingestion** (receives transactions)
- **Risk** (authoritative decisions)  
- **Rules** (versioned policy)
- **Anomaly** (ML/model versions)
- **Graph** (Neo4j relationships)
- **Cases** (investigations)
- **Notifications** (delivery attempts)
- **Audit** (evidence integrity)
- **Profile** (behavioral features)
- **Reference** (MCC, watchlist, FX)
- **Analytics** (CQRS read models)

## Security and data

Use synthetic identifiers only. Never submit PANs, CVVs, bank credentials, or real personal information. `FRAUD_API_KEY` optionally protects domain APIs with `X-API-Key`; enter the same key in the console. This is a single shared local credential, not production RBAC. Keep the service bound to localhost. Interactive documentation and health/metrics are not a substitute for secured production ingress.

Hash chaining detects certain record modifications, but it is not administrator-proof immutability. Production requires externally anchored checkpoints, retention-locked storage, and independent access controls. This project does not claim PCI DSS certification, regulatory compliance, production availability, throughput, or fraud-detection accuracy.

## Repository guide

| Location | Purpose |
| --- | --- |
| `backend/` | Runnable API and detection implementation |
| `frontend/` | Dependency-free responsive analyst console |
| `tests/` | Automated prototype tests |
| `docs/MASTER_ARCHITECTURE.md` | Consolidated architecture and requirements analysis |
| `docs/ERROR_DETECTION.md` | Critical review of errors and assumptions in the brief |
| `docs/AI_USAGE.md` | AI assistance disclosure and required human review |
| `diagrams/` | Architecture diagram sources |
| `api-specs/` | API and event contracts |
| `configs/` | Detection and infrastructure design configurations |
| `samples/` | Deployment examples, not a turnkey production platform |
| `presentation/` | Board presentation material |
| `daily-commits/` | Honest work log and mapping to the 15-day assignment |

## Verify

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m compileall -q backend tests
```

Additional design-contract validation:

```sh
.venv/bin/python -m pip install -r samples/validation-requirements.txt
.venv/bin/python samples/validate_configs.py
node --check frontend/app.js
docker compose config --quiet
```

## Hosting

This project can be deployed to Render using the free tier with Docker:

```sh
# 1. Fork/Clone this repository
# 2. Create a Render account at https://render.com
# 3. Create a new Web Service
# 4. Connect your GitHub repository
# 5. Render will auto-detect render.yaml and build the Docker image
# 6. Click "Create Web Service"

# The service will be available at:
# https://shieldpay-fraud.onrender.com
# API docs: https://shieldpay-fraud.onrender.com/docs
```

**Note**: Free tier services sleep after 15 minutes of inactivity. The first request after sleep may take a few seconds to wake up.

### Manual Deployment

```sh
# Build and run locally
docker build -t shieldpay .
docker run -p 8000:8000 shieldpay

# Or with Python
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn backend.app:app --host 0.0.0.0 --port 8000
```

## Default dashboard: PaySim replay

Open the dashboard and click **Run simulation**. No key is required.
The app replays 25 rows from a bundled 100-row PaySim excerpt, scoring each
through the normal transaction pipeline and refreshing the dashboard as it arrives.
After 100 rows it wraps. Source labels are visible in transaction details.
This is historical synthetic-dataset replay, not a live payment feed or trained model.
See [source, license and field adaptations](samples/PAYSIM.md).

The public demo uses `/demo/api/v1` and a separate SQLite database.
**Connection settings → API key** switches to the customer workspace at
`/api/v1`. Submit your own tokenized transactions with the form or
`POST /api/v1/transactions` using `X-API-Key`. Clear the key to return to PaySim.
Render's generated `FRAUD_API_KEY` protects the customer workspace only;
keep the existing Render key. This prototype has one service key, not
per-customer accounts.

The CSV is included in the Docker image: no Kaggle credentials, startup
download or manual database import is needed. A free Render redeploy clears
replay history but keeps the bundled CSV. Deploy the latest `main` commit and
hard-refresh the browser to get the new default. Local verification:
`python -m pytest -q`.

## Legacy offline dataset importers

The scripts below are experimental and are not used by dashboard replay.
Their field mappings need review before importing external data; use the
bundled PaySim replay above for the working demo.

Several popular public datasets can be loaded into this system:

### IEEE-CIS Fraud Detection (Kaggle)

The most popular real-world dataset with rich transaction features.

```sh
# Download from: https://www.kaggle.com/c/ieee-fraud-detection/data
# Expected files: train_transaction.csv, train_identity.csv

.venv/bin/python scripts/load_ieee_cis.py \
  data/train_transaction.csv \
  data/train_identity.csv \
  10000 \  # optional: limit rows
  backend/data/fraud.db
```

### PaySim Synthetic Dataset (Kaggle)

A realistic synthetic mobile money dataset.

```sh
# Download from: https://www.kaggle.com/datasets/ealaxi/paysim1
# Expected file: PS_20174392719_1491204439457_log.csv

.venv/bin/python scripts/load_paysim.py \
  data/PS_20174392719_1491204439457_log.csv \
  10000 \
  backend/data/fraud.db
```

### Generic CSV Loader

For any custom dataset:

```sh
# Generate sample column mapping
.venv/bin/python scripts/load_csv.py --sample-mapping

# Load your dataset
.venv/bin/python scripts/load_csv.py \
  data/transactions.csv \
  --mapping configs/dataset_mappings/custom.json \
  --limit 10000
```

### Column Mapping Format

```json
{
  "id": "transaction_id or TransactionID",
  "card_token": "card_id or card1",
  "amount": "amount or TransactionAmt",
  "currency": "USD or EUR (converted to INR)",
  "merchant_id": "merchant_id or ProductCD",
  "mcc": "mcc or type",
  "channel": "channel or type (POS,ECOM,ATM,UPI)",
  "country": "country or P_emaildomain",
  "device_id": "device_id or device_token",
  "timestamp": "timestamp or TransactionDT",
  "is_fraud": "isFraud (optional, for labels)"
}
```

## Limitations

The legacy IEEE-CIS importer assumes a currency conversion and geography that
are not established by the anonymized dataset. Those assumptions are not
dataset facts. The default dashboard replay does not use that importer.
