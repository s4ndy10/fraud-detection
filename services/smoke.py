"""Run inside the Compose network to verify real Kafka delivery and Neo4j replay."""

import os
import time
import uuid

import httpx

from services.graph import driver, project, snapshot


def main():
    suffix = uuid.uuid4().hex
    payment = {"id": "smoke_" + suffix, "card_token": "tok_" + suffix, "amount": 500,
               "merchant_id": "merchant_smoke", "mcc": "5411", "channel": "POS",
               "country": "IN", "device_id": "device_" + suffix}
    with httpx.Client(base_url="http://ingestion:8000", timeout=10,
                      headers={"X-API-Key": os.environ.get("FRAUD_API_KEY", "")}) as client:
        response = client.post("/api/v1/transactions", json=payment)
        response.raise_for_status()
        result = response.json()
        for _ in range(60):
            graph = client.get("/api/v1/graph")
            if graph.status_code == 200 and any(
                    edge["source"] == "card:" + payment["card_token"] for edge in graph.json()["edges"]):
                break
            time.sleep(1)
        else:
            raise AssertionError("Kafka-to-Neo4j projection did not appear within 60 seconds")
        assert graph.json()["source"] == "neo4j"
        retry = client.post("/api/v1/transactions", json=payment)
        retry.raise_for_status()
        assert retry.json()["idempotent"]
        receipt = client.get("/api/v1/receipts/" + payment["id"])
        receipt.raise_for_status()
        assert receipt.json()["status"] == "completed"
    event = {"schema_version": 1, "event_type": "transaction.scored",
             "transaction": result["transaction"], "decision": result["decision"]}
    with driver() as db:
        project(db, event)
        project(db, event)
        edge = next(edge for edge in snapshot(db)["edges"] if edge["source"] == "card:" + payment["card_token"])
        assert edge["transaction_count"] == 1, edge
    print("PASS: ingestion receipt → API decision → Kafka → Neo4j → UI graph; idempotent submission and graph replay")


if __name__ == "__main__":
    main()
