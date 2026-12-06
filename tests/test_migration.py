import json
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from services.outbox import publish_batch


PAYMENT = {"id": "migration_test", "card_token": "tok_migration_alpha", "amount": 500,
           "merchant_id": "merchant_test", "mcc": "5411", "channel": "POS",
           "country": "IN", "device_id": "device_test"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "fraud.db", api_key="")) as client:
        yield client


def pending(client):
    with client.app.state.store.session() as db:
        return db.execute("SELECT * FROM outbox WHERE published_at IS NULL").fetchall()


def test_decision_and_outbox_atomicity_and_idempotency(client):
    assert client.post("/api/v1/transactions", json=PAYMENT).status_code == 200
    assert client.post("/api/v1/transactions", json=PAYMENT).json()["idempotent"]
    rows = pending(client)
    assert len(rows) == 1
    event = json.loads(rows[0]["payload"])
    assert event["transaction"]["id"] == PAYMENT["id"]
    assert event["decision"]["action"] == "approve"
    # Force event persistence to fail: the decision and audit must roll back too.
    with client.app.state.store.session(write=True) as db:
        db.execute("""CREATE TRIGGER reject_event BEFORE INSERT ON outbox
                      BEGIN SELECT RAISE(ABORT, 'forced outbox failure'); END""")
    with pytest.raises(Exception, match="forced outbox failure"):
        client.post("/api/v1/transactions", json={**PAYMENT, "id": "rolled_back"})
    assert len(client.get("/api/v1/transactions").json()["items"]) == 1
    assert len(client.get("/api/v1/audit").json()["items"]) == 2


@pytest.mark.parametrize("failure", ["error", "timeout"])
def test_unacknowledged_delivery_remains_pending_then_recovers(client, failure):
    client.post("/api/v1/transactions", json=PAYMENT)
    producer = Mock()
    if failure == "error":
        producer.produce.side_effect = lambda *args, **kw: kw["on_delivery"]("broker unavailable", None)
    with pytest.raises(RuntimeError, match="acknowledge"):
        publish_batch(client.app.state.store, producer)
    assert len(pending(client)) == 1
    producer.produce.side_effect = lambda *args, **kw: kw["on_delivery"](None, None)
    assert publish_batch(client.app.state.store, producer) == 1
    assert not pending(client)
    assert publish_batch(client.app.state.store, producer) == 0


def test_graph_outage_is_explicit_and_does_not_block_decisions(client, monkeypatch):
    monkeypatch.setenv("GRAPH_SERVICE_URL", "http://graph-api:8000")
    monkeypatch.setattr(httpx, "get", Mock(side_effect=httpx.ConnectError("offline")))
    assert client.get("/api/v1/graph").status_code == 503
    assert client.post("/api/v1/transactions", json=PAYMENT).status_code == 200


def test_graph_service_response_reaches_ui(client, monkeypatch):
    monkeypatch.setenv("GRAPH_SERVICE_URL", "http://graph-api:8000")
    monkeypatch.setenv("GRAPH_API_KEY", "service-test-key")
    response = httpx.Response(200, json={"nodes": [], "edges": [], "source": "neo4j"},
                              request=httpx.Request("GET", "http://graph-api:8000/graph"))
    get = Mock(return_value=response)
    monkeypatch.setattr(httpx, "get", get)
    assert client.get("/api/v1/graph").json()["source"] == "neo4j"
    assert get.call_args.kwargs["headers"]["X-API-Key"] == "service-test-key"
