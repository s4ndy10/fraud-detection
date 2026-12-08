from fastapi.testclient import TestClient

from backend.app import create_app
from backend.dataset import rows


def test_public_replay_with_customer_auth_and_isolation(tmp_path):
    with TestClient(create_app(tmp_path / "customer.db", api_key="customer-secret")) as client:
        assert client.get("/api/v1/dashboard/metrics").status_code == 401
        public = "/demo/api/v1"
        assert client.get(public + "/dashboard/metrics").json()["total_transactions"] == 0
        result = client.post(public + "/simulate", json={"count": 4})
        assert result.status_code == 200
        items = result.json()["items"]
        assert [item["transaction"]["amount"] for item in items] == [
            float(row["amount"]) for row in rows()[:4]]
        assert items[2]["transaction"]["dataset"]["is_fraud"] == 1
        assert client.get(public + "/dashboard/metrics").json()["total_transactions"] == 4
        assert client.get(public + "/audit/verify").json()["valid"]
        headers = {"X-API-Key": "customer-secret"}
        assert client.get("/api/v1/dashboard/metrics", headers=headers).json()["total_transactions"] == 0
        transaction = dict(items[0]["transaction"])
        transaction.pop("dataset")
        assert client.post(public + "/transactions", json=transaction).status_code == 403
        assert client.post("/api/v1/transactions", json=transaction).status_code == 401
        assert client.post("/api/v1/transactions", json=transaction, headers=headers).status_code == 200
        assert client.get(public + "/dashboard/metrics").json()["total_transactions"] == 4


def test_replay_cursor_wrap_and_restart(tmp_path):
    path = tmp_path / "replay.db"
    with TestClient(create_app(path, api_key="secret")) as client:
        first = client.post("/demo/api/v1/simulate", json={"count": 25}).json()["items"][0]
        for _ in range(3):
            assert client.post("/demo/api/v1/simulate", json={}).status_code == 200
    with TestClient(create_app(path, api_key="secret")) as client:
        item = client.post("/demo/api/v1/simulate", json={"count": 1}).json()["items"][0]
        assert item["transaction"]["dataset"]["row"] == 0
        assert item["transaction"]["amount"] == first["transaction"]["amount"]
        assert item["transaction"]["id"] != first["transaction"]["id"]
        assert item["transaction"]["card_token"] != first["transaction"]["card_token"]
        assert client.get("/demo/api/v1/audit/verify").json()["valid"]
        assert client.post("/demo/api/v1/simulate", json={"count": 26}).status_code == 422


def test_missing_dataset_is_explicit(tmp_path, monkeypatch):
    monkeypatch.setenv("FRAUD_DATASET_PATH", str(tmp_path / "missing.csv"))
    with TestClient(create_app(tmp_path / "missing.db", api_key="")) as client:
        assert client.post("/demo/api/v1/simulate", json={}).status_code == 503
        assert client.get("/demo/api/v1/dashboard/metrics").json()["total_transactions"] == 0
