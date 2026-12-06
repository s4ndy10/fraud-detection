from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.engine import action_for


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "fraud.db", api_key="")) as client:
        yield client


def payment(**overrides):
    return {"id": "test_transaction", "card_token": "tok_test_alpha", "amount": 500,
            "currency": "INR", "merchant_id": "merchant_test", "mcc": "5411", "channel": "POS",
            "country": "IN", "device_id": "device_test", **overrides}


def post(client, **overrides):
    response = client.post("/api/v1/transactions", json=payment(**overrides))
    assert response.status_code == 200, response.text
    return response.json()


def test_seeded_rule_coverage_and_health(client):
    rules = client.get("/api/v1/rules").json()["items"]
    assert len(rules) == 20
    assert {category: sum(r["category"] == category for r in rules) for category in {r["category"] for r in rules}} == {
        "velocity": 5, "amount": 3, "geo": 3, "mcc": 3, "watchlist": 2, "behavioral": 2, "device": 2}
    assert client.get("/healthz").json()["status"] == "ok"
    assert "fraud_transactions_total 0" in client.get("/metrics").text


def test_idempotency_and_conflict(client):
    first = post(client)
    again = post(client)
    assert first["decision"] == again["decision"]
    assert again["idempotent"] is True
    assert client.post("/api/v1/transactions", json=payment(amount=600)).status_code == 409
    assert len(client.get("/api/v1/transactions").json()["items"]) == 1
    assert len(client.get("/api/v1/audit").json()["items"]) == 2


def test_concurrent_idempotent_requests(client):
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda _: client.post("/api/v1/transactions", json=payment()), range(16)))
    assert all(response.status_code == 200 for response in responses)
    assert sum(not response.json()["idempotent"] for response in responses) == 1
    assert client.get("/api/v1/dashboard/metrics").json()["total_transactions"] == 1
    assert client.get("/api/v1/audit/verify").json()["valid"] is True


@pytest.mark.parametrize("score,action", [(0, "approve"), (199, "approve"), (200, "step_up"), (599, "step_up"),
                                         (600, "review"), (799, "review"), (800, "decline"), (1000, "decline")])
def test_thresholds(score, action):
    assert action_for(score) == action
    assert action_for(score, blocked=True) == "decline"


@pytest.mark.parametrize("override", [{"card_token": "4111111111111111"}, {"card_token": "tok_4111111111111111"},
                                      {"cvv": "123"}, {"pan": "4111111111111111"}, {"amount": -1},
                                      {"amount": 1.001}, {"currency": "USD"}, {"channel": "WEB"},
                                      {"country": "IND"}, {"timestamp": "2026-01-01T00:00:00"}])
def test_input_validation(client, override):
    assert client.post("/api/v1/transactions", json=payment(**override)).status_code == 422
    assert client.get("/api/v1/dashboard/metrics").json()["total_transactions"] == 0


def test_block_case_workflow_and_immutable_decision(client):
    result = post(client, card_token="tok_watchlisted_demo")
    assert result["decision"]["blocked"] is True
    assert result["decision"]["action"] == "decline"
    case_id = result["case_id"]
    assert client.put(f"/api/v1/cases/{case_id}/decision", json={"decision": "escalate", "notes": "Needs analyst review"}).json()["status"] == "escalated"
    decision = {"decision": "confirmed_fraud", "notes": "Synthetic confirmation"}
    assert client.put(f"/api/v1/cases/{case_id}/decision", json=decision).json()["status"] == "confirmed_fraud"
    assert client.put(f"/api/v1/cases/{case_id}/decision", json=decision).status_code == 200
    assert client.put(f"/api/v1/cases/{case_id}/decision", json={"decision": "false_positive", "notes": "Change"}).status_code == 409
    assert client.get("/api/v1/transactions/test_transaction/risk-score").json() == result["decision"]
    assert client.get("/api/v1/audit/verify").json()["valid"] is True


def test_temporal_history_and_statistical_baseline(client):
    base = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    for index in range(5):
        post(client, id=f"history_{index}", timestamp=(base + timedelta(hours=index)).isoformat(), amount=100)
    result = post(client, id="anomaly", timestamp=(base + timedelta(hours=6)).isoformat(), amount=10000)
    assert result["decision"]["model"]["trained"] is False
    assert result["decision"]["model"]["baseline_samples"] == 5
    assert any(signal["category"] == "statistical" for signal in result["decision"]["signals"])
    late = post(client, id="earlier", timestamp=(base - timedelta(days=1)).isoformat())
    assert late["decision"]["features"]["history_count"] == 0
    assert late["decision"]["features"]["count_24h"] == 1


def test_nested_rule_versioning_and_validation(client):
    rule = {"name": "Nested rule", "category": "amount", "weight": 600, "conditions": {"all": [
        {"field": "amount", "op": "gte", "value": 10},
        {"any": [{"field": "channel", "op": "in", "value": ["POS", "ATM"]}, {"not": {"field": "country", "op": "eq", "value": "IN"}}]}]}}
    created = client.post("/api/v1/rules", json=rule).json()
    assert created["version"] == 1
    result = post(client)
    assert result["decision"]["action"] == "review"
    assert result["case_id"] is not None
    changed = client.put(f"/api/v1/rules/{created['id']}", json={**rule, "weight": 0, "expected_version": 1})
    assert changed.json()["version"] == 2
    assert client.put(f"/api/v1/rules/{created['id']}", json={**rule, "expected_version": 1}).status_code == 409
    assert len(client.get(f"/api/v1/rules/{created['id']}/versions").json()["items"]) == 2
    assert client.get("/api/v1/transactions/test_transaction/risk-score").json()["rule_matches"][0]["version"] == 1
    assert client.post("/api/v1/rules", json={**rule, "conditions": {"field": "amount", "op": "gte", "value": "bad"}}).status_code == 422


def test_audit_detects_tampering_and_tail_deletion(client):
    post(client)
    store = client.app.state.store
    with store.session(write=True) as db:
        db.execute("UPDATE audit SET event='tampered' WHERE sequence=2")
    verification = client.get("/api/v1/audit/verify").json()
    assert verification["valid"] is False
    assert verification["checked"] == 1
    with store.session(write=True) as db:
        db.execute("DELETE FROM audit WHERE sequence=2")
    assert client.get("/api/v1/audit/verify").json()["valid"] is False


def test_atomic_rollback_on_audit_failure(client, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("Injected audit failure")
    monkeypatch.setattr(client.app.state.store, "audit", fail)
    with pytest.raises(RuntimeError, match="Injected audit failure"):
        post(client, amount=600000)
    assert client.get("/api/v1/transactions").json()["items"] == []
    assert client.get("/api/v1/cases").json()["items"] == []


def test_simulations_graph_metrics(client):
    for scenario in ("normal", "velocity", "high_value", "fraud_ring"):
        response = client.post("/api/v1/simulate", json={"scenario": scenario})
        assert response.status_code == 200
        assert response.json()["items"]
    graph = client.get("/api/v1/graph").json()
    assert graph["nodes"] and graph["edges"]
    items = client.get("/api/v1/transactions").json()["items"]
    assert any(signal["category"] == "graph" for item in items for signal in item["decision"]["signals"])
    metrics = client.get("/api/v1/dashboard/metrics").json()
    assert metrics["total_transactions"] == 26
    assert sum(metrics["channels"].values()) == 26
    assert sum(metrics["decisions"].values()) == 26
    assert metrics["decisions"]["decline"] > 0
    assert metrics["decisions"]["review"] > 0
    assert metrics["total_amount"] == round(sum(item["amount"] for item in items), 2)
    assert client.get("/api/v1/audit/verify").json()["valid"] is True


def test_auth_and_persistence(tmp_path):
    path = tmp_path / "persist.db"
    with TestClient(create_app(path, api_key="test-secret")) as first:
        assert first.get("/healthz").status_code == 200
        assert first.get("/api/v1/rules").status_code == 401
        assert first.get("/api/v1/rules", headers={"X-API-Key": "wrong"}).status_code == 401
        assert first.post("/api/v1/transactions", json=payment(), headers={"X-API-Key": "test-secret"}).status_code == 200
    with TestClient(create_app(path, api_key="")) as second:
        assert len(second.get("/api/v1/transactions").json()["items"]) == 1
        assert len(second.get("/api/v1/rules").json()["items"]) == 20
        assert second.get("/api/v1/audit/verify").json()["checked"] == 2


def test_rejected_credentials_are_not_echoed(client):
    response = client.post("/api/v1/transactions", json=payment(pan="4111111111111111", cvv="987"))
    assert response.status_code == 422
    assert "4111111111111111" not in response.text
    assert "987" not in response.text
    assert client.get("/api/v1/audit/verify").json()["checked"] == 1


def test_case_filter_and_rule_pagination(client):
    first = post(client, card_token="tok_watchlisted_demo")
    post(client, id="another", card_token="tok_watchlisted_demo")
    client.put(f"/api/v1/cases/{first['case_id']}/decision", json={"decision": "escalate", "notes": "Review"})
    result = client.get("/api/v1/cases?status=open&limit=1").json()
    assert result["total"] == 1
    assert result["items"][0]["status"] == "open"
    assert client.get("/api/v1/cases?status=invalid").status_code == 422
    rules = client.get("/api/v1/rules?limit=2&offset=1").json()
    assert rules["total"] == 20
    assert len(rules["items"]) == 2
    assert rules["items"][0]["id"] == "rule_02"


def test_timestamp_bounds_and_fractional_ordering(client):
    assert client.post("/api/v1/transactions", json=payment(timestamp="0001-01-01T00:00:00Z")).status_code == 422
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    assert client.post("/api/v1/transactions", json=payment(timestamp=future)).status_code == 422
    post(client, id="fraction", timestamp="2026-01-01T12:00:00.100000Z")
    earlier = post(client, id="whole", timestamp="2026-01-01T12:00:00Z")
    assert earlier["decision"]["features"]["history_count"] == 0
    later = post(client, id="later", timestamp="2026-01-01T12:00:00.200000Z")
    assert later["decision"]["features"]["history_count"] == 2
