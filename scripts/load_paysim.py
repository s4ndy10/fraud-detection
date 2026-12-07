#!/usr/bin/env python3
"""
Load PaySim synthetic financial dataset and convert to ShieldPay transaction format.

Dataset: https://www.kaggle.com/datasets/ealaxi/paysim1
Expected file: PS_20174392719_1491204439457_log.csv (or similar)
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
import uuid
import os
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.schemas import TransactionInput
from backend.storage import Store, canonical, digest, utcnow


# PaySim type to ShieldPay channel
TYPE_TO_CHANNEL = {
    'PAYMENT': 'POS',
    'TRANSFER': 'UPI',
    'CASH_OUT': 'ATM',
    'DEBIT': 'POS',
    'CASH_IN': 'ECOM',
}

# Map step (1-744 hours) to timestamp
def step_to_timestamp(step, base_date=datetime(2026, 1, 1, tzinfo=timezone.utc)):
    """Convert PaySim step (hour) to ISO timestamp."""
    return base_date + timedelta(hours=int(step))


def load_paysim(csv_path, limit=None):
    """Load PaySim CSV."""
    print(f"Loading PaySim data from {csv_path}...")
    df = pd.read_csv(csv_path)
    if limit:
        df = df.head(limit)
    print(f"Loaded {len(df)} transactions")
    return df


def map_paysim_to_shieldpay(row):
    """Map PaySim row to ShieldPay TransactionInput."""
    # Create card token from nameOrig (sender)
    name_orig = str(row['nameOrig'])
    card_token = f"tok_paysim_{name_orig}"
    
    # Create device from nameOrig + nameDest (simplified)
    name_dest = str(row['nameDest'])
    device_id = f"device_paysim_{name_orig}_{name_dest}"
    
    # Merchant from nameDest
    merchant_id = f"merchant_paysim_{name_dest}"
    
    # Type to channel and MCC
    tx_type = row['type']
    channel = TYPE_TO_CHANNEL.get(tx_type, 'POS')
    
    # MCC based on type
    mcc_map = {
        'PAYMENT': '5411',     # Grocery
        'TRANSFER': '6051',    # Quasi-cash
        'CASH_OUT': '6011',    # ATM
        'DEBIT': '5411',       # Grocery
        'CASH_IN': '5812',     # Restaurant
    }
    mcc = mcc_map.get(tx_type, '5411')
    
    # Amount - convert to INR (assuming USD)
    amount_usd = float(row['amount'])
    amount_inr = round(amount_usd * 83, 2)
    
    # Timestamp from step
    timestamp = step_to_timestamp(row['step']).isoformat()
    
    # Country - use US as default (PaySim is synthetic)
    country = 'US'
    
    return TransactionInput(
        id=f"paysim_{int(row['step'])}_{name_orig}",
        card_token=card_token,
        amount=amount_inr,
        currency="INR",
        merchant_id=merchant_id,
        mcc=mcc,
        channel=channel,
        country=country,
        device_id=device_id,
        timestamp=timestamp
    )


def load_to_database(df, db_path, batch_size=1000):
    """Load transactions into ShieldPay database."""
    print(f"Initializing database at {db_path}...")
    store = Store(db_path)
    store.initialize()
    
    from backend.engine import score_transaction
    from datetime import timedelta
    
    print(f"Processing {len(df)} transactions...")
    success = 0
    failed = 0
    
    for i in range(0, len(df), batch_size):
        batch = df.iloc[i:i+batch_size]
        with store.session(write=True) as db:
            for _, row in batch.iterrows():
                try:
                    tx = map_paysim_to_shieldpay(row)
                    tx_dict = tx.model_dump(mode="json")
                    tx_dict["id"] = tx_dict["id"] or f"txn_{uuid.uuid4().hex}"
                    fingerprint = digest(tx_dict)
                    tx_dict["timestamp"] = tx_dict["timestamp"] or utcnow()
                    
                    # Check for existing
                    existing = db.execute("SELECT * FROM transactions WHERE id=?", (tx_dict["id"],)).fetchone()
                    if existing:
                        if existing["fingerprint"] != fingerprint:
                            failed += 1
                            continue
                        continue
                    
                    # Score the transaction
                    since = (datetime.fromisoformat(tx_dict["timestamp"]) - timedelta(days=30)).isoformat()
                    history = [json.loads(r["payload"]) for r in db.execute(
                        "SELECT payload FROM transactions WHERE card_token=? AND timestamp>=? AND timestamp<=? ORDER BY timestamp,rowid",
                        (tx_dict["card_token"], since, tx_dict["timestamp"]))]
                    
                    cards = {r["card_token"] for r in db.execute(
                        "SELECT DISTINCT card_token FROM transactions WHERE device_id=? AND timestamp>=? AND timestamp<=?",
                        (tx_dict["device_id"], since, tx_dict["timestamp"]))}
                    
                    fraud_cards = {r["card_token"] for r in db.execute(
                        "SELECT t.card_token,c.payload FROM transactions t JOIN cases c ON t.id=c.transaction_id "
                        "WHERE t.timestamp<=?", (tx_dict["timestamp"],))
                        if json.loads(r["payload"])["status"] == "confirmed_fraud"
                        and json.loads(r["payload"])["updated_at"] <= tx_dict["timestamp"]}
                    
                    rules = [json.loads(r["payload"]) for r in db.execute("SELECT payload FROM rules ORDER BY id")]
                    fraud_neighbors = len((cards & fraud_cards) - {tx_dict["card_token"]})
                    
                    decision = score_transaction(tx_dict, history, cards, fraud_neighbors, rules)
                    decision["latency_ms"] = 1.0
                    decision["latency_scope"] = "dataset import"
                    
                    case_id = "case_" + uuid.uuid4().hex if decision["action"] in ("review", "decline") else None
                    case = None
                    
                    db.execute("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)", (
                        tx_dict["id"], fingerprint, tx_dict["card_token"], tx_dict["device_id"], tx_dict["timestamp"],
                        canonical(tx_dict), canonical(decision), case_id))
                    
                    if case_id:
                        now = utcnow()
                        case = {"id": case_id, "transaction_id": tx_dict["id"], "status": "open", "score": decision["score"],
                                "action": decision["action"], "created_at": now, "updated_at": now, "notes": "", "transaction": tx_dict}
                        db.execute("INSERT INTO cases VALUES (?,?,?)", (case_id, tx_dict["id"], canonical(case)))
                    
                    store.audit(db, "transaction.scored", tx_dict["id"], {"transaction": tx_dict, "decision": decision, "case": case})
                    
                    # Add to outbox
                    event = {"event_id": "evt_" + uuid.uuid4().hex, "event_type": "transaction.scored",
                             "schema_version": 1, "occurred_at": utcnow(),
                             "transaction": tx_dict, "decision": decision}
                    db.execute("INSERT INTO outbox(event_id,topic,partition_key,payload) VALUES (?,?,?,?)",
                               (event["event_id"], "shieldpay.transaction.scored.v1", tx_dict["card_token"], canonical(event)))
                    
                    success += 1
                    
                except Exception as e:
                    print(f"Error processing row: {e}")
                    failed += 1
        
        if (i // batch_size + 1) % 10 == 0:
            print(f"  Processed {min(i + batch_size, len(df))} / {len(df)} (success: {success}, failed: {failed})")
    
    print(f"Done! Success: {success}, Failed: {failed}")
    return success, failed


if __name__ == "__main__":
    import json
    
    if len(sys.argv) < 2:
        print("Usage: python load_paysim.py <PS_20174392719_1491204439457_log.csv> [limit] [output_db]")
        print("Example: python load_paysim.py data/PS_20174392719_1491204439457_log.csv 10000 backend/data/fraud.db")
        sys.exit(1)
    
    csv_path = sys.argv[1]
    limit = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else None
    db_path = sys.argv[3] if len(sys.argv) > 3 else "backend/data/fraud.db"
    
    df = load_paysim(csv_path, limit)
    load_to_database(df, db_path)