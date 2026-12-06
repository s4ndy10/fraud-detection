"""Small ingestion API/gateway with durable receipts and automatic retry."""

import hmac
import json
import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from backend.schemas import SimulationInput, TransactionInput
from backend.simulation import payments
from services.receipts import ReceiptConflict, Receipts, public_receipt

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent.parent


def deliver(store, client, row):
    if row["status"] != "pending":
        return store.get(row["id"])
    store.attempted(row["id"])
    try:
        response = client.post("/api/v1/transactions", json=json.loads(row["payload"]))
        if response.status_code == 200:
            result = response.json()
            if result["transaction"]["id"] != row["id"] or not isinstance(result["decision"], dict):
                raise ValueError("Invalid decision response")
            store.finish(row["id"], 200, result)
        elif response.status_code in (400, 409, 422):
            store.finish(row["id"], response.status_code, response.json())
        # Timeouts, 5xx, 429 and service-auth failures stay pending for recovery.
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        log.warning("Decision delivery pending for receipt %s", row["id"])
    return store.get(row["id"])


def reconcile(store, client, stop):
    while not stop.wait(5):
        try:
            for row in store.pending():
                if stop.is_set():
                    return
                deliver(store, client, row)
        except Exception:
            log.exception("Receipt reconciliation failed; will retry")


def create_app(db_path=None, api_key=None, transport=None, background=True):
    store = Receipts(db_path or os.environ.get("INGESTION_DB_PATH", ROOT / "data/receipts.db"))
    key = api_key if api_key is not None else os.environ.get("FRAUD_API_KEY", "")

    @asynccontextmanager
    async def lifespan(app):
        store.initialize()
        with httpx.Client(base_url=os.environ.get("DECISION_SERVICE_URL", "http://decision-api:8000"),
                          headers={"X-API-Key": key}, timeout=5, transport=transport) as client:
            app.state.client = client
            stop = threading.Event()
            worker = threading.Thread(target=reconcile, args=(store, client, stop), daemon=True)
            if background:
                worker.start()
            try:
                yield
            finally:
                stop.set()
                if background:
                    await run_in_threadpool(worker.join)

    app = FastAPI(title="ShieldPay Ingestion", version="1.0.0", lifespan=lifespan)
    app.state.receipts = store
    header = APIKeyHeader(name="X-API-Key", auto_error=False)

    def authorize(supplied: str | None = Depends(header)):
        if key and (not supplied or not hmac.compare_digest(supplied, key)):
            raise HTTPException(401, "A valid X-API-Key is required")

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": item["loc"], "msg": item["msg"], "type": item["type"]} for item in error.errors()]})

    api = APIRouter(prefix="/api/v1", dependencies=[Depends(authorize)])

    def submit(body, defer=False):
        try:
            row = store.accept(body)
        except ReceiptConflict as error:
            raise HTTPException(409, str(error))
        cached = row["status"] == "completed"
        if not defer:
            row = deliver(store, app.state.client, row)
        if row["status"] == "pending":
            return JSONResponse(status_code=202, content=public_receipt(row),
                                headers={"Location": "/api/v1/receipts/" + row["id"], "Retry-After": "5"})
        result = json.loads(row["result"])
        if cached:
            result["idempotent"] = True
        return JSONResponse(status_code=row["response_code"], content=result)

    @api.post("/transactions")
    def transaction(body: TransactionInput):
        return submit(body)

    @api.get("/receipts/{transaction_id}")
    def receipt(transaction_id: str):
        row = store.get(transaction_id)
        if row is None:
            raise HTTPException(404, "Receipt not found")
        return public_receipt(row)

    @api.get("/receipts")
    def receipts(limit: int = Query(50, ge=1, le=200)):
        with store.session() as db:
            rows = db.execute("SELECT * FROM receipts ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return {"items": [public_receipt(dict(row)) for row in rows], "counts": store.counts()}

    @api.post("/simulate")
    def simulate(body: SimulationInput):
        items, defer = [], False
        for payment in payments(body.scenario):
            response = submit(payment, defer)
            item = json.loads(response.body)
            items.append(item)
            defer = defer or response.status_code == 202
        pending = sum(item.get("status") == "pending" for item in items)
        return {"scenario": body.scenario, "items": items, "pending": pending}

    @api.api_route("/{path:path}", methods=["GET", "POST", "PUT"])
    async def proxy(path: str, request: Request):
        # Only legacy rule/case writes are forwarded; submissions must use receipts.
        if request.method != "GET" and not (
                request.method == "POST" and path == "rules" or
                request.method == "PUT" and (path.startswith("rules/") or path.startswith("cases/"))):
            raise HTTPException(404, "Route not found")
        try:
            response = await run_in_threadpool(
                app.state.client.request, request.method, "/api/v1/" + path,
                params=request.query_params.multi_items(), content=await request.body(),
                headers={"Content-Type": request.headers.get("content-type", "application/json")})
        except httpx.HTTPError:
            raise HTTPException(503, "Decision service unavailable")
        return Response(content=response.content, status_code=response.status_code,
                        media_type=response.headers.get("content-type", "application/json"))

    @app.get("/healthz")
    def health():
        store.counts()
        return {"status": "ok", "service": "ingestion", "storage": "sqlite"}

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics():
        return "# TYPE fraud_receipts_pending gauge\n" + f"fraud_receipts_pending {store.counts().get('pending', 0)}\n"

    app.include_router(api)
    app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
    return app


app = create_app()
