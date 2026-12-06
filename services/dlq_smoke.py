"""Inject synthetic bad/good events into one partition and verify recovery."""

import base64
import json
import os
import time
import uuid

from confluent_kafka import Consumer, Producer

from services.graph import DLQ_TOPIC, SOURCE_TOPIC, driver, snapshot


def main():
    suffix = uuid.uuid4().hex
    bad = ("invalid-json-" + suffix).encode()
    transaction = {"id": "dlq_test_" + suffix, "card_token": "tok_" + suffix,
                   "amount": 500, "merchant_id": "merchant_dlq_test", "mcc": "5411",
                   "channel": "POS", "country": "IN", "device_id": "device_" + suffix}
    event = {"schema_version": 1, "event_type": "transaction.scored",
             "transaction": transaction, "decision": {"score": 0}}
    config = {"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP_SERVERS"]}
    producer = Producer({**config, "enable.idempotence": True})
    deliveries = []
    for value in (bad, json.dumps(event).encode()):
        producer.produce(SOURCE_TOPIC, partition=0, key=suffix, value=value,
                         on_delivery=lambda error, message: deliveries.append(error))
    producer.flush(15)
    assert deliveries == [None, None], deliveries
    consumer = Consumer({**config, "group.id": "dlq-smoke-" + suffix,
                         "auto.offset.reset": "earliest", "enable.auto.commit": False})
    consumer.subscribe([DLQ_TOPIC])
    try:
        found = False
        deadline = time.monotonic() + 60
        with driver() as db:
            while time.monotonic() < deadline:
                message = consumer.poll(1)
                if message is not None:
                    assert not message.error(), message.error()
                    record = json.loads(message.value())
                    found |= base64.b64decode(record["payload_base64"]) == bad
                projected = any(n["label"] == transaction["card_token"] for n in snapshot(db)["nodes"])
                if found and projected:
                    print("PASS: invalid event retained in DLQ; following valid event in same partition reached Neo4j")
                    return
        raise AssertionError("DLQ or following graph update missing")
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
