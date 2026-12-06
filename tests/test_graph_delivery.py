import base64
import json
from unittest.mock import Mock

import pytest

from services import graph


def message(value):
    result = Mock()
    result.value.return_value = value
    result.key.return_value = b"test-card"
    result.topic.return_value = graph.SOURCE_TOPIC
    result.partition.return_value = 0
    result.offset.return_value = 42
    return result


@pytest.mark.parametrize("value", [b"broken-json", b"null", b"[]",
                                   b'{"schema_version":1,"event_type":"transaction.scored"}'])
def test_invalid_event_quarantined_before_commit(value):
    consumer, producer = Mock(), Mock()
    def deliver(*args, **kwargs):
        consumer.commit.assert_not_called()
        kwargs["on_delivery"](None, None)
    producer.produce.side_effect = deliver
    item = message(value)
    graph.handle_message(Mock(), consumer, producer, item)
    record = json.loads(producer.produce.call_args.kwargs["value"])
    assert base64.b64decode(record["payload_base64"]) == value
    assert record["failure_id"].endswith(":0:42")
    consumer.commit.assert_called_once_with(message=item, asynchronous=False)


@pytest.mark.parametrize("failure", ["timeout", "error"])
def test_dlq_failure_keeps_offset(failure):
    consumer, producer = Mock(), Mock()
    if failure == "error":
        producer.produce.side_effect = lambda *args, **kw: kw["on_delivery"]("offline", None)
    with pytest.raises(RuntimeError, match="not acknowledged"):
        graph.handle_message(Mock(), consumer, producer, message(b"invalid"))
    consumer.commit.assert_not_called()


def test_database_failure_is_retried_not_quarantined(monkeypatch):
    consumer, producer = Mock(), Mock()
    monkeypatch.setattr(graph, "validate_event", lambda event: event)
    monkeypatch.setattr(graph, "project", Mock(side_effect=RuntimeError("database offline")))
    with pytest.raises(RuntimeError, match="database offline"):
        graph.handle_message(Mock(), consumer, producer, message(b"{}"))
    consumer.commit.assert_not_called()
    producer.produce.assert_not_called()
