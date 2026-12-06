"""Decision owner's relay. Only this worker and the decision API share SQLite."""

import logging
import os
import time

from confluent_kafka import Producer

from backend.storage import Store, utcnow

log = logging.getLogger(__name__)


def publish_batch(store, producer):
    with store.session() as db:
        rows = db.execute("SELECT * FROM outbox WHERE published_at IS NULL ORDER BY rowid LIMIT 100").fetchall()
    for row in rows:
        results = []
        producer.produce(row["topic"], key=row["partition_key"], value=row["payload"],
                         on_delivery=lambda error, message: results.append(error))
        producer.flush(15)
        if not results or results[0] is not None:
            raise RuntimeError("Kafka did not acknowledge the outbox event")
        # A crash before this update causes redelivery. Consumers must be idempotent.
        with store.session(write=True) as db:
            db.execute("UPDATE outbox SET published_at=? WHERE event_id=?", (utcnow(), row["event_id"]))
        log.info("Published event %s to %s", row["event_id"][:16], row["topic"])
    return len(rows)


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
    log.setLevel(logging.INFO)
    
    db_path = os.environ.get("FRAUD_DB_PATH", "/data/fraud.db")
    bootstrap = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    
    store = Store(db_path)
    store.initialize()
    producer = Producer({"bootstrap.servers": bootstrap,
                         "enable.idempotence": True, "delivery.timeout.ms": 10000})
    log.info("Outbox relay started: DB=%s, Kafka=%s", db_path, bootstrap)
    
    backoff = 1
    while True:
        try:
            count = publish_batch(store, producer)
            if count == 0:
                backoff = min(30, backoff * 1.5)
                time.sleep(1)
            else:
                backoff = 1
                if count < 100:
                    time.sleep(0.5)
        except Exception:
            log.exception("Outbox delivery failed; pending events will be retried")
            time.sleep(backoff)


if __name__ == "__main__":
    main()
