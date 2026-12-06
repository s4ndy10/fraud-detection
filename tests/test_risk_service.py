import grpc
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.engine import score_transaction, seeded_rules
from services.risk import make_server, remote_score
from services import risk_pb2, risk_pb2_grpc


PAYMENT = {"id": "rpc_test", "card_token": "tok_rpc_test", "amount": 500,
           "currency": "INR", "merchant_id": "merchant_test", "mcc": "5411",
           "channel": "POS", "country": "IN", "device_id": "device_test",
           "timestamp": "2026-01-01T00:00:00+00:00"}


def test_real_grpc_matches_local_scoring_and_checks_auth(monkeypatch):
    monkeypatch.setenv("RISK_API_KEY", "rpc-test-key")
    server, port = make_server("127.0.0.1:0")
    server.start()
    try:
        with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = risk_pb2_grpc.RiskScoringStub(channel)
            assert stub.Health(risk_pb2.HealthRequest(), timeout=2).ready
        args = (PAYMENT, [], set(), 0, seeded_rules())
        assert remote_score(f"127.0.0.1:{port}", *args) == score_transaction(*args)
        # The client sends an empty key when unset; server rejects empty keys.
        monkeypatch.delenv("RISK_API_KEY")
        with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
            assert not risk_pb2_grpc.RiskScoringStub(channel).Health(risk_pb2.HealthRequest(), timeout=2).ready
        with pytest.raises(grpc.RpcError) as error:
            remote_score(f"127.0.0.1:{port}", *args)
        assert error.value.code() == grpc.StatusCode.UNAUTHENTICATED
    finally:
        server.stop(0).wait()


def test_unavailable_risk_rolls_back_then_same_id_recovers(tmp_path, monkeypatch):
    monkeypatch.setenv("RISK_API_KEY", "rpc-test-key")
    server, port = make_server("127.0.0.1:0")
    monkeypatch.setenv("RISK_SERVICE_TARGET", f"127.0.0.1:{port}")
    with TestClient(create_app(tmp_path / "rpc.db", api_key="")) as client:
        assert client.post("/api/v1/transactions", json=PAYMENT).status_code == 503
        assert not client.get("/api/v1/transactions").json()["items"]
        assert client.get("/api/v1/operations/outbox").json()["pending_events"] == 0
        server.start()
        try:
            assert client.post("/api/v1/transactions", json=PAYMENT).status_code == 200
            assert client.post("/api/v1/transactions", json=PAYMENT).json()["idempotent"]
        finally:
            server.stop(0).wait()
