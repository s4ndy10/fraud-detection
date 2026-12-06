import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app as decision_app
from services.ingestion import create_app, deliver


PAYMENT = {"id": "ingestion_test", "card_token": "tok_ingestion_test", "amount": 500,
           "merchant_id": "merchant_test", "mcc": "5411", "channel": "POS",
           "country": "in", "device_id": "device_test"}


@pytest.fixture
def stack(tmp_path):
    with TestClient(decision_app(tmp_path / "decisions.db", api_key="test-key")) as decision:
        behavior = {"offline": False, "drop_reply": False}

        def dispatch(request):
            if behavior["offline"]:
                raise httpx.ConnectError("decision offline")
            result = decision.request(request.method, str(request.url),
                                      content=request.content, headers=dict(request.headers))
            if behavior["drop_reply"]:
                behavior["drop_reply"] = False
                raise httpx.ReadTimeout("reply lost after commit")
            return httpx.Response(result.status_code, content=result.content,
                                  headers={"content-type": result.headers.get("content-type", "application/json")})

        app = create_app(tmp_path / "receipts.db", api_key="test-key",
                         transport=httpx.MockTransport(dispatch), background=False)
        with TestClient(app, headers={"X-API-Key": "test-key"}) as client:
            yield client, decision, behavior


def retry(client):
    for row in client.app.state.receipts.pending():
        deliver(client.app.state.receipts, client.app.state.client, row)


def test_receipts_idempotency_conflict_and_owned_storage(stack):
    client, decision, _ = stack
    assert client.post("/api/v1/transactions", json=PAYMENT).status_code == 200
    assert client.post("/api/v1/transactions", json=PAYMENT).json()["idempotent"]
    assert client.post("/api/v1/transactions", json={**PAYMENT, "amount": 600}).status_code == 409
    assert client.get("/api/v1/receipts/" + PAYMENT["id"]).json()["status"] == "completed"
    with client.app.state.receipts.session() as db:
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='transactions'").fetchone()
    with decision.app.state.store.session() as db:
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='receipts'").fetchone()
        assert db.execute("SELECT count(*) FROM transactions").fetchone()[0] == 1


def test_offline_receipt_survives_reopen_and_reconciles(stack):
    client, decision, behavior = stack
    behavior["offline"] = True
    response = client.post("/api/v1/transactions", json={**PAYMENT, "id": None})
    assert response.status_code == 202
    identifier = response.json()["transaction_id"]
    assert response.headers["location"].endswith(identifier)
    from services.receipts import Receipts
    reopened = Receipts(client.app.state.receipts.path)
    assert reopened.get(identifier)["status"] == "pending"
    timestamp = json.loads(reopened.get(identifier)["payload"])["timestamp"]
    behavior["offline"] = False
    retry(client)
    row = client.get("/api/v1/receipts/" + identifier).json()
    assert row["status"] == "completed"
    assert row["result"]["transaction"]["timestamp"] == timestamp
    assert client.get("/api/v1/receipts").json()["counts"] == {"completed": 1}


def test_lost_reply_reconciles_without_duplicate_decision_or_event(stack):
    client, decision, behavior = stack
    behavior["drop_reply"] = True
    assert client.post("/api/v1/transactions", json=PAYMENT).status_code == 202
    retry(client)
    assert client.get("/api/v1/receipts/" + PAYMENT["id"]).json()["status"] == "completed"
    with decision.app.state.store.session() as db:
        assert db.execute("SELECT count(*) FROM transactions").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 1


def test_concurrent_submissions_share_one_receipt_and_decision(stack):
    client, decision, _ = stack
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: client.post("/api/v1/transactions", json=PAYMENT), range(8)))
    assert all(response.status_code == 200 for response in responses)
    assert len(client.get("/api/v1/receipts").json()["items"]) == 1
    with decision.app.state.store.session() as db:
        assert db.execute("SELECT count(*) FROM transactions").fetchone()[0] == 1


def test_simulation_uses_receipts_and_stops_waiting_after_outage(stack):
    client, _, behavior = stack
    behavior["offline"] = True
    result = client.post("/api/v1/simulate", json={"scenario": "velocity"}).json()
    assert result["pending"] == 12
    rows = client.app.state.receipts.pending()
    assert len(rows) == 12
    assert sum(row["attempts"] for row in rows) == 1
    behavior["offline"] = False
    retry(client)
    assert client.get("/api/v1/receipts").json()["counts"]["completed"] == 12


def test_auth_validation_and_proxy_routes(stack):
    client, _, _ = stack
    assert client.get("/api/v1/receipts", headers={"X-API-Key": "wrong"}).status_code == 401
    response = client.post("/api/v1/transactions", json={**PAYMENT, "pan": "secret-value"})
    assert response.status_code == 422
    assert "secret-value" not in response.text
    assert client.get("/api/v1/rules").status_code == 200
    assert client.post("/api/v1/transactions/", json=PAYMENT).status_code == 404
    assert client.get("/api/v1/receipts/missing").status_code == 404
