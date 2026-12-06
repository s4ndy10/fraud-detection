"""Neo4j-owned graph API and Kafka projection worker."""

import hmac
import base64
import json
import logging
import os
import time
from contextlib import asynccontextmanager

from confluent_kafka import Consumer, Producer
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import APIKeyHeader
from neo4j import GraphDatabase

from backend.schemas import TransactionInput

log = logging.getLogger(__name__)
SOURCE_TOPIC = "shieldpay.transaction.scored.v1"
DLQ_TOPIC = "shieldpay.graph.dead-letter.v1"


def driver():
    return GraphDatabase.driver(os.environ["NEO4J_URI"],
                               auth=("neo4j", os.environ["NEO4J_PASSWORD"]))


def initialize(db):
    with db.session() as session:
        for label in ("Card", "Device", "Transaction"):
            session.run(f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE").consume()


def validate_event(event):
    if not isinstance(event, dict):
        raise ValueError("Event must be an object")
    if event.get("schema_version") != 1 or event.get("event_type") != "transaction.scored":
        raise ValueError("Unsupported graph event")
    transaction = TransactionInput.model_validate(event.get("transaction"))
    if not transaction.id:
        raise ValueError("Persisted transaction ID required")
    decision = event.get("decision")
    if not isinstance(decision, dict):
        raise ValueError("Decision must be an object")
    score = decision.get("score")
    if type(score) is not int or not 0 <= score <= 1000:
        raise ValueError("Invalid risk score")
    return event


def handle_message(db, consumer, producer, message):
    try:
        event = validate_event(json.loads(message.value()))
    except (ValueError, TypeError) as error:
        # Store exact bytes for investigation without logging rejected payloads.
        record = {
            "schema_version": 1,
            "failure_id": f"{message.topic()}:{message.partition()}:{message.offset()}",
            "source_topic": message.topic(), "source_partition": message.partition(),
            "source_offset": message.offset(), "error_type": type(error).__name__,
            "payload_base64": base64.b64encode(message.value() or b"").decode(),
            "key_base64": base64.b64encode(message.key() or b"").decode(),
        }
        delivered = []
        producer.produce(DLQ_TOPIC, key=record["failure_id"], value=json.dumps(record),
                         on_delivery=lambda error, message: delivered.append(error))
        producer.flush(15)
        if not delivered or delivered[0] is not None:
            raise RuntimeError("DLQ delivery not acknowledged; source offset retained")
        log.warning("Invalid event quarantined: %s", record["failure_id"])
    else:
        # Infrastructure failures propagate; valid events must remain retryable.
        project(db, event)
    consumer.commit(message=message, asynchronous=False)


def project(db, event):
    validate_event(event)
    transaction = event["transaction"]
    # One immutable transaction node per decision makes replay safe. Counts are
    # derived from these nodes rather than incremented on each event delivery.
    with db.session() as session:
        session.execute_write(lambda tx: tx.run("""
            MERGE (t:Transaction {id: $id})
            ON CREATE SET t.score = $score
            MERGE (c:Card {id: $card})
            MERGE (d:Device {id: $device})
            MERGE (c)-[:MADE]->(t)
            MERGE (t)-[:USED]->(d)
        """, id=transaction["id"], score=event["decision"]["score"],
            card=transaction["card_token"], device=transaction["device_id"]).consume())


def snapshot(db):
    with db.session() as session:
        rows = session.run("""
            MATCH (c:Card)-[:MADE]->(t:Transaction)-[:USED]->(d:Device)
            RETURN c.id AS card, d.id AS device, count(t) AS count, max(t.score) AS score
            ORDER BY card, device
            LIMIT 1000
        """).data()
    nodes, edges = {}, []
    for row in rows:
        for kind in ("card", "device"):
            key = kind + ":" + row[kind]
            node = nodes.setdefault(key, {"id": key, "label": row[kind], "type": kind, "risk_score": 0})
            node["risk_score"] = max(node["risk_score"], row["score"])
        edges.append({"source": "card:" + row["card"], "target": "device:" + row["device"],
                      "transaction_count": row["count"]})
    return {"nodes": list(nodes.values()), "edges": edges, "source": "neo4j", "consistency": "eventual"}


@asynccontextmanager
async def lifespan(app):
    with driver() as db:
        initialize(db)
        app.state.graph = db
        yield


app = FastAPI(title="ShieldPay Graph Service", lifespan=lifespan)
key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def authorize(key: str | None = Depends(key_header)):
    expected = os.environ["GRAPH_API_KEY"]
    if not expected or not key or not hmac.compare_digest(key, expected):
        raise HTTPException(401, "A valid service key is required")


@app.get("/healthz")
def health():
    app.state.graph.verify_connectivity()
    return {"status": "ok", "storage": "neo4j"}


@app.get("/graph", dependencies=[Depends(authorize)])
def graph():
    return snapshot(app.state.graph)


def consume():
    logging.basicConfig(level=logging.INFO)
    consumer = Consumer({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP_SERVERS"],
                         "group.id": "shieldpay-graph-v1", "auto.offset.reset": "earliest",
                         "enable.auto.commit": False})
    producer = Producer({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP_SERVERS"],
                         "enable.idempotence": True, "delivery.timeout.ms": 10000})
    try:
        with driver() as db:
            initialize(db)
            consumer.subscribe([SOURCE_TOPIC])
            while True:
                message = consumer.poll(1)
                if message is None:
                    continue
                if message.error():
                    raise RuntimeError(str(message.error()))
                handle_message(db, consumer, producer, message)
    finally:
        consumer.close()


if __name__ == "__main__":
    while True:
        try:
            consume()
        except Exception:
            log.exception("Graph consumer stopped; restarting from committed offsets")
            time.sleep(5)
