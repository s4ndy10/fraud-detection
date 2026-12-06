"""Kafka inspection and explicit corrected-event replay for local operators."""

import argparse
import json
import os
import time
import uuid
from pathlib import Path

from confluent_kafka import Consumer, Producer, TopicPartition

from services.graph import DLQ_TOPIC, SOURCE_TOPIC, validate_event


def consumer():
    return Consumer({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP_SERVERS"],
                     "group.id": "shieldpay-graph-v1", "enable.auto.commit": False})


def inspect_record(client, partition, offset):
    client.assign([TopicPartition(DLQ_TOPIC, partition, offset)])
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        message = client.poll(1)
        if message is None:
            continue
        if message.error():
            raise RuntimeError(str(message.error()))
        if message.offset() != offset:
            raise ValueError("Requested DLQ offset is no longer available")
        return json.loads(message.value())
    raise TimeoutError("DLQ record not found within 10 seconds")


def replay(record, corrected, producer):
    validate_event(corrected)
    if record.get("source_topic") != SOURCE_TOPIC or not record.get("failure_id"):
        raise ValueError("Unsupported DLQ source")
    event = {**corrected, "event_id": "replay_" + uuid.uuid4().hex,
             "replay_of": record["failure_id"]}
    delivered = []
    producer.produce(SOURCE_TOPIC, key=event["transaction"]["card_token"],
                     value=json.dumps(event),
                     on_delivery=lambda error, message: delivered.append(error))
    producer.flush(15)
    if not delivered or delivered[0] is not None:
        raise RuntimeError("Replay not acknowledged; safe to retry with immutable transaction identity")
    return {"event_id": event["event_id"], "replay_of": event["replay_of"], "published": True}


def status(client):
    results = {}
    for topic in (SOURCE_TOPIC, DLQ_TOPIC):
        metadata = client.list_topics(topic, timeout=10).topics[topic]
        if metadata.error:
            raise RuntimeError(str(metadata.error))
        partitions = []
        for partition in sorted(metadata.partitions):
            tp = TopicPartition(topic, partition)
            low, high = client.get_watermark_offsets(tp, timeout=10)
            row = {"partition": partition, "retained_records": high - low,
                   "earliest_offset": low, "next_offset": high}
            if topic == SOURCE_TOPIC:
                committed = client.committed([tp], timeout=10)[0].offset
                row.update(committed_offset=committed,
                           pending_records=max(0, high - max(low, committed)))
            partitions.append(row)
        results[topic] = partitions
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    for name in ("inspect", "replay"):
        command = commands.add_parser(name)
        command.add_argument("--partition", type=int, required=True)
        command.add_argument("--offset", type=int, required=True)
        if name == "replay":
            command.add_argument("--corrected-file", type=Path, required=True)
    args = parser.parse_args()
    client = consumer()
    try:
        if args.command == "status":
            result = status(client)
        else:
            record = inspect_record(client, args.partition, args.offset)
            if args.command == "inspect":
                result = record
            else:
                producer = Producer({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP_SERVERS"],
                                     "enable.idempotence": True, "delivery.timeout.ms": 10000})
                result = replay(record, json.loads(args.corrected_file.read_text()), producer)
        print(json.dumps(result, indent=2))
    finally:
        client.close()


if __name__ == "__main__":
    main()
