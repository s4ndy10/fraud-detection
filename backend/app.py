"""Run locally: python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000.

Interactive API documentation: http://127.0.0.1:8000/docs.
FRAUD_DB_PATH overrides backend/data/fraud.db. FRAUD_API_KEY enables API auth.
This is one local application, not a distributed microservices runtime.
"""

import hmac
import json
import logging
import os
import time
import uuid
import httpx
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles

from .engine import score_transaction
from .schemas import CaseDecision, RuleInput, SimulationInput, TransactionInput
from .storage import Store, canonical, digest, utcnow
from .simulation import payments
from .dataset import rows as dataset_rows, replay
from threading import Lock

# Structured logging setup
log = logging.getLogger("shieldpay")
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')


ROOT = Path(__file__).resolve().parent.parent


def create_app(db_path=None, api_key=None, _demo=False):
    store = Store(db_path or os.environ.get("FRAUD_DB_PATH", ROOT / "backend/data/fraud.db"))
    configured_key = api_key if api_key is not None else os.environ.get("FRAUD_API_KEY", "")
    replay_lock = Lock()
    demo = None

    @asynccontextmanager
    async def lifespan(application):
        store.initialize()
        if demo is not None:
            demo.state.store.initialize()
        yield

    app = FastAPI(title="Fraud Detection Local Prototype", version="1.0.0", lifespan=lifespan,
                  description="Token-only INR transactions. Statistical anomaly baseline, not trained ML. Bind to 127.0.0.1 for local use.")
    app.state.store = store
    key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Validation must not echo rejected payment credentials back to clients.
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]})

    def authorize(key: str | None = Depends(key_header)):
        if configured_key and (key is None or not hmac.compare_digest(key, configured_key)):
            raise HTTPException(401, "A valid X-API-Key is required")

    api = APIRouter(prefix="/api/v1", dependencies=[Depends(authorize)])

    def result_from_row(row, idempotent=False):
        return {"transaction": json.loads(row["payload"]), "decision": json.loads(row["decision"]),
                "case_id": row["case_id"], "idempotent": idempotent}

    def submit(body, source=None):
        started = time.perf_counter()
        transaction = body.model_dump(mode="json")
        if source is not None:
            transaction["dataset"] = source
        transaction["id"] = transaction["id"] or "txn_" + uuid.uuid4().hex
        fingerprint = digest(transaction)
        transaction["timestamp"] = body.timestamp.isoformat(timespec="microseconds") if body.timestamp else utcnow()
        with store.session(write=True) as db:
            existing = db.execute("SELECT * FROM transactions WHERE id=?", (transaction["id"],)).fetchone()
            if existing:
                if existing["fingerprint"] != fingerprint:
                    raise HTTPException(409, "Transaction ID already exists with a different payload")
                return result_from_row(existing, True)
            since = (datetime.fromisoformat(transaction["timestamp"]) - timedelta(days=30)).isoformat()
            history = [json.loads(row["payload"]) for row in db.execute(
                "SELECT payload FROM transactions WHERE card_token=? AND timestamp>=? AND timestamp<=? ORDER BY timestamp,rowid",
                (transaction["card_token"], since, transaction["timestamp"]))]
            cards = {row["card_token"] for row in db.execute(
                "SELECT DISTINCT card_token FROM transactions WHERE device_id=? AND timestamp>=? AND timestamp<=?",
                (transaction["device_id"], since, transaction["timestamp"]))}
            fraud_cards = {row["card_token"] for row in db.execute(
                "SELECT t.card_token,c.payload FROM transactions t JOIN cases c ON t.id=c.transaction_id "
                "WHERE t.timestamp<=?", (transaction["timestamp"],))
                if json.loads(row["payload"])["status"] == "confirmed_fraud"
                and json.loads(row["payload"])["updated_at"] <= transaction["timestamp"]}
            rules = [json.loads(row["payload"]) for row in db.execute("SELECT payload FROM rules ORDER BY id")]
            fraud_neighbors = len((cards & fraud_cards) - {transaction["card_token"]})
            risk_target = None if _demo else os.environ.get("RISK_SERVICE_TARGET")
            if risk_target:
                import grpc
                from services.risk import remote_score
                try:
                    decision = remote_score(risk_target, transaction, history, cards, fraud_neighbors, rules)
                except grpc.RpcError:
                    raise HTTPException(503, "Risk service unavailable; retry with the same transaction ID")
            else:
                decision = score_transaction(transaction, history, cards, fraud_neighbors, rules)
            decision["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
            decision["latency_scope"] = "validation complete through scoring, includes write-lock wait; excludes commit and HTTP overhead"
            case_id = "case_" + uuid.uuid4().hex if decision["action"] in ("review", "decline") else None
            db.execute("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)", (
                transaction["id"], fingerprint, transaction["card_token"], transaction["device_id"], transaction["timestamp"],
                canonical(transaction), canonical(decision), case_id))
            case = None
            if case_id:
                now = utcnow()
                case = {"id": case_id, "transaction_id": transaction["id"], "status": "open", "score": decision["score"],
                        "action": decision["action"], "created_at": now, "updated_at": now, "notes": "", "transaction": transaction}
                db.execute("INSERT INTO cases VALUES (?,?,?)", (case_id, transaction["id"], canonical(case)))
            store.audit(db, "transaction.scored", transaction["id"], {"transaction": transaction, "decision": decision, "case": case})
            log.info("Transaction scored", extra={"tx_id": transaction["id"], "score": decision["score"], "action": decision["action"], "case_id": case_id})
            event = {"event_id": "evt_" + uuid.uuid4().hex, "event_type": "transaction.scored",
                     "schema_version": 1, "occurred_at": utcnow(),
                     "transaction": transaction, "decision": decision}
            db.execute("INSERT INTO outbox(event_id,topic,partition_key,payload) VALUES (?,?,?,?)",
                       (event["event_id"], "shieldpay.transaction.scored.v1", transaction["card_token"], canonical(event)))
            return {"transaction": transaction, "decision": decision, "case_id": case_id, "idempotent": False}

    @api.post("/transactions", status_code=200)
    def create_transaction(body: TransactionInput):
        if _demo:
            raise HTTPException(403, "Use the optional API-key connection to submit your own transactions")
        return submit(body)

    @api.get("/transactions")
    def transactions(limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)):
        with store.session() as db:
            return {"items": [{**json.loads(row["payload"]), "decision": json.loads(row["decision"]), "case_id": row["case_id"]}
                              for row in db.execute("SELECT * FROM transactions ORDER BY timestamp DESC,rowid DESC LIMIT ? OFFSET ?", (limit, offset))]}

    @api.get("/transactions/{transaction_id}/risk-score")
    def risk_score(transaction_id: str):
        with store.session() as db:
            row = db.execute("SELECT decision FROM transactions WHERE id=?", (transaction_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Transaction not found")
            return json.loads(row["decision"])

    @api.get("/cases")
    def cases(limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0),
              status: Literal["open", "escalated", "confirmed_fraud", "false_positive"] | None = None):
        with store.session() as db:
            where = " WHERE json_extract(payload, '$.status')=?" if status else ""
            args = (status,) if status else ()
            total = db.execute("SELECT count(*) FROM cases" + where, args).fetchone()[0]
            return {"items": [json.loads(row["payload"]) for row in db.execute(
                "SELECT payload FROM cases" + where + " ORDER BY rowid DESC LIMIT ? OFFSET ?", (*args, limit, offset))],
                "total": total, "limit": limit, "offset": offset}

    @api.put("/cases/{case_id}/decision")
    def case_decision(case_id: str, body: CaseDecision):
        with store.session(write=True) as db:
            row = db.execute("SELECT payload FROM cases WHERE id=?", (case_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Case not found")
            case = json.loads(row["payload"])
            status = "escalated" if body.decision == "escalate" else body.decision
            if case["status"] in ("confirmed_fraud", "false_positive"):
                if case["status"] == status and case["notes"] == body.notes:
                    return case
                raise HTTPException(409, "Resolved cases cannot be changed")
            old_status = case["status"]
            case.update(status=status, notes=body.notes, updated_at=utcnow())
            db.execute("UPDATE cases SET payload=? WHERE id=?", (canonical(case), case_id))
            store.audit(db, "case.decision", case_id, {"previous_status": old_status, "decision": body.decision, "case": case})
            return case

    @api.get("/rules")
    def rules(limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)):
        with store.session() as db:
            return {"items": [json.loads(row["payload"]) for row in db.execute(
                "SELECT payload FROM rules ORDER BY id LIMIT ? OFFSET ?", (limit, offset))],
                "total": db.execute("SELECT count(*) FROM rules").fetchone()[0], "limit": limit, "offset": offset}

    @api.post("/rules", status_code=201)
    def create_rule(body: RuleInput):
        if body.expected_version is not None:
            raise HTTPException(422, "expected_version applies only to updates")
        rule = {**body.model_dump(exclude={"expected_version"}), "id": "rule_" + uuid.uuid4().hex, "version": 1}
        with store.session(write=True) as db:
            db.execute("INSERT INTO rules VALUES (?,?)", (rule["id"], canonical(rule)))
            db.execute("INSERT INTO rule_versions VALUES (?,?,?)", (rule["id"], 1, canonical(rule)))
            store.audit(db, "rule.created", rule["id"], rule)
        return rule

    @api.put("/rules/{rule_id}")
    def update_rule(rule_id: str, body: RuleInput):
        with store.session(write=True) as db:
            row = db.execute("SELECT payload FROM rules WHERE id=?", (rule_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Rule not found")
            previous = json.loads(row["payload"])
            if body.expected_version is not None and body.expected_version != previous["version"]:
                raise HTTPException(409, "Rule version has changed")
            rule = {**body.model_dump(exclude={"expected_version"}), "id": rule_id, "version": previous["version"] + 1}
            db.execute("UPDATE rules SET payload=? WHERE id=?", (canonical(rule), rule_id))
            db.execute("INSERT INTO rule_versions VALUES (?,?,?)", (rule_id, rule["version"], canonical(rule)))
            store.audit(db, "rule.updated", rule_id, {"previous": previous, "rule": rule})
        return rule

    @api.get("/rules/{rule_id}/versions")
    def rule_versions(rule_id: str):
        with store.session() as db:
            rows = db.execute("SELECT payload FROM rule_versions WHERE rule_id=? ORDER BY version", (rule_id,)).fetchall()
            if not rows:
                raise HTTPException(404, "Rule not found")
            return {"items": [json.loads(row["payload"]) for row in rows]}

    def metrics_snapshot():
        decisions = dict.fromkeys(("approve", "step_up", "review", "decline"), 0)
        channels = dict.fromkeys(("POS", "ECOM", "ATM", "UPI"), 0)
        timeline = defaultdict(lambda: {"total": 0, "flagged": 0, "amount": 0})
        total, amount, latency, flagged = 0, 0, 0, 0
        with store.session() as db:
            rule_count = db.execute("SELECT count(*) FROM rules").fetchone()[0]
            for row in db.execute("SELECT payload,decision FROM transactions"):
                transaction, decision = json.loads(row["payload"]), json.loads(row["decision"])
                is_flagged = decision["action"] != "approve"
                total += 1
                amount += round(transaction["amount"] * 100)
                latency += decision["latency_ms"]
                flagged += is_flagged
                decisions[decision["action"]] += 1
                channels[transaction["channel"]] += 1
                day = timeline[transaction["timestamp"][:10]]
                day["total"] += 1
                day["flagged"] += is_flagged
                day["amount"] += round(transaction["amount"] * 100)
        return {"total_transactions": total, "total_amount": amount / 100, "flagged_transactions": flagged,
                "approval_rate": round(decisions["approve"] / total * 100, 2) if total else 0,
                "average_latency_ms": round(latency / total, 3) if total else 0,
                "decisions": decisions, "channels": channels,
                "timeline": [{"date": date, **values, "amount": values["amount"] / 100} for date, values in sorted(timeline.items())],
                "active_rules": rule_count}

    @api.get("/dashboard/metrics")
    def dashboard_metrics():
        return metrics_snapshot()

    @api.get("/audit/verify")
    def verify_audit():
        with store.session() as db:
            return store.verify(db)

    @api.get("/audit")
    def audit(limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)):
        with store.session() as db:
            return {"items": [{**dict(row), "payload": json.loads(row["payload"])} for row in
                              db.execute("SELECT * FROM audit ORDER BY sequence DESC LIMIT ? OFFSET ?", (limit, offset))]}

    @api.get("/graph")
    def graph():
        graph_url = None if _demo else os.environ.get("GRAPH_SERVICE_URL")
        if graph_url:
            try:
                response = httpx.get(graph_url.rstrip("/") + "/graph", timeout=3,
                                     headers={"X-API-Key": os.environ.get("GRAPH_API_KEY", "")})
                response.raise_for_status()
                return response.json()
            except (httpx.HTTPError, ValueError):
                raise HTTPException(503, "Graph service unavailable; transaction processing is still available")
        nodes, edges = {}, Counter()
        with store.session() as db:
            for row in db.execute("SELECT card_token,device_id,decision FROM transactions"):
                score = json.loads(row["decision"])["score"]
                card, device = "card:" + row["card_token"], "device:" + row["device_id"]
                for node_id, label, kind in [(card, row["card_token"], "card"), (device, row["device_id"], "device")]:
                    node = nodes.setdefault(node_id, {"id": node_id, "label": label, "type": kind, "risk_score": 0})
                    node["risk_score"] = max(node["risk_score"], score)
                edges[(card, device)] += 1
        return {"nodes": list(nodes.values()), "edges": [{"source": source, "target": target, "transaction_count": count}
                                                         for (source, target), count in edges.items()]}

    @api.post("/simulate")
    def simulate(body: SimulationInput):
        if body.scenario == "dataset":
            with replay_lock:
                try:
                    records = dataset_rows()
                except (OSError, ValueError) as exc:
                    raise HTTPException(503, "Dataset unavailable; configure FRAUD_DATASET_PATH") from exc
                items = []
                for _ in range(body.count):
                    with store.session() as db:
                        position = db.execute(
                            "SELECT count(*) FROM transactions WHERE id LIKE 'paysim_%'").fetchone()[0]
                    index = position % len(records)
                    payment, source = replay(records[index], index, position // len(records))
                    items.append(submit(payment, source))
                return {"scenario": "dataset", "source": "PaySim", "items": items,
                        "dataset_rows": len(records)}
        return {"scenario": body.scenario, "items": [submit(payment) for payment in payments(body.scenario)]}

    @app.get("/healthz")
    def health():
        with store.session() as db:
            db.execute("SELECT 1").fetchone()
        return {"status": "ok", "storage": "sqlite",
                "mode": "graph_microservice" if os.environ.get("GRAPH_SERVICE_URL") else "local_prototype"}

    @api.get("/operations/outbox")
    def outbox_status():
        with store.session() as db:
            row = db.execute(
                "SELECT count(*) AS pending, min(json_extract(payload,'$.occurred_at')) AS oldest "
                "FROM outbox WHERE published_at IS NULL").fetchone()
        age = max(0, (datetime.now(timezone.utc) - datetime.fromisoformat(row["oldest"])).total_seconds()) if row["oldest"] else 0
        return {"pending_events": row["pending"], "oldest_pending_seconds": round(age, 3)}

    @app.get("/metrics", response_class=PlainTextResponse)
    def prometheus_metrics():
        snapshot = metrics_snapshot()
        backlog = outbox_status()
        return ("# HELP fraud_transactions_total Persisted transactions\n# TYPE fraud_transactions_total counter\n"
                f"fraud_transactions_total {snapshot['total_transactions']}\n"
                "# TYPE fraud_flagged_transactions_total counter\n"
                f"fraud_flagged_transactions_total {snapshot['flagged_transactions']}\n"
                "# TYPE fraud_average_latency_ms gauge\n"
                f"fraud_average_latency_ms {snapshot['average_latency_ms']}\n"
                "# TYPE fraud_outbox_pending gauge\n"
                f"fraud_outbox_pending {backlog['pending_events']}\n"
                "# TYPE fraud_outbox_oldest_pending_seconds gauge\n"
                f"fraud_outbox_oldest_pending_seconds {backlog['oldest_pending_seconds']}\n")

    app.include_router(api)
    if not _demo:
        demo = create_app(str(store.path) + ".demo.db", api_key="", _demo=True)
        app.mount("/demo", demo)
    frontend = ROOT / "frontend"
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app


app = create_app()
