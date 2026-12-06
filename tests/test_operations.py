from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from services.graph import SOURCE_TOPIC
from services.operations import replay


EVENT = {"schema_version": 1, "event_type": "transaction.scored",
         "transaction": {"id": "replay_test", "card_token": "tok_replay_test", "amount": 500,
                         "merchant_id": "merchant_test", "mcc": "5411", "channel": "POS",
                         "country": "IN", "device_id": "device_test"},
         "decision": {"score": 0}}


def test_replay_validates_and_preserves_provenance():
    producer = Mock()
    producer.produce.side_effect = lambda *args, **kw: kw["on_delivery"](None, None)
    result = replay({"source_topic": SOURCE_TOPIC, "failure_id": "source:0:42"}, EVENT, producer)
    assert result["replay_of"] == "source:0:42"
    assert result["published"]
    producer.reset_mock()
    with pytest.raises(ValueError):
        replay({"source_topic": SOURCE_TOPIC, "failure_id": "source:0:42"}, {}, producer)
    producer.produce.assert_not_called()


def test_replay_requires_acknowledgement():
    with pytest.raises(RuntimeError, match="not acknowledged"):
        replay({"source_topic": SOURCE_TOPIC, "failure_id": "source:0:42"}, EVENT, Mock())


def test_backlog_and_metrics(tmp_path):
    with TestClient(create_app(tmp_path / "test.db", api_key="")) as client:
        assert client.get("/api/v1/operations/outbox").json()["pending_events"] == 0
        assert client.post("/api/v1/transactions", json=EVENT["transaction"]).status_code == 200
        assert client.get("/api/v1/operations/outbox").json()["pending_events"] == 1
        assert "fraud_outbox_pending 1" in client.get("/metrics").text
