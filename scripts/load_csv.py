#!/usr/bin/env python3
"""
Generic CSV loader for fraud detection datasets.

Maps common CSV columns to ShieldPay transaction format.

Usage:
    python scripts/load_csv.py data.csv --mapping config.json [--limit N] [--db path]
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
import uuid
import json
import sys
import os
from pathlib import Path
import argparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.schemas import TransactionInput
from backend.storage import Store, canonical, digest, utcnow
from backend.engine import score_transaction


DEFAULT_MAPPING = {
    "id": "transaction_id",
    "card_token": "card_id",
    "amount": "amount",
    "currency": "currency",
    "merchant_id": "merchant_id",
    "mcc": "mcc",
    "channel": "channel",
    "country": "country",
    "device_id": "device_id",
    "timestamp": "timestamp",
    # Optional for fraud labels
    "is_fraud": "is_fraud",
}


def load_mapping(mapping_file):
    """Load column mapping from JSON file."""
    if mapping_file and os.path.exists(mapping_file):
        with open(mapping_file) as f:
            return json.load(f)
    return DEFAULT_MAPPING


def parse_timestamp(val, default=None):
    """Parse various timestamp formats."""
    if pd.isna(val):
        return default
    if isinstance(val, (int, float)):
        # Assume unix timestamp or hours from epoch
        if val > 1e12:  # milliseconds
            return datetime.fromtimestamp(val / 1000, tz=timezone.utc)
        elif val > 1e10:  # seconds
            return datetime.fromtimestamp(val, tz=timezone.utc)
        else:  # hours from reference
            return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(hours=int(val))
    if isinstance(val, str):
        # Try ISO format first
        try:
            return datetime.fromisoformat(val.replace('Z', '+00:00'))
        except ValueError:
            pass
        # Try common formats
        for fmt in ['%Y-%m-%d %H:%M:%S', '%Y/%m/%d %H:%M:%S', '%d-%m-%Y %H:%M:%S']:
            try:
                return datetime.strptime(val, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    return default


def map_row(row, mapping, row_idx):
    """Map a DataFrame row to TransactionInput."""
    def get(col, default=None):
        mapped = mapping.get(col)
        if mapped and mapped in row.index:
            val = row[mapped]
            return val if not pd.isna(val) else default
        return default
    
    # Generate deterministic card_token if not provided
    card_token = get('card_token')
    if not card_token:
        # Use id or row index as fallback
        card_token = f"tok_csv_{get('id', row_idx)}"
    elif not str(card_token).startswith('tok_'):
        card_token = f"tok_{card_token}"
    
    # Generate device_id if not provided
    device_id = get('device_id')
    if not device_id:
        device_id = f"device_csv_{card_token}"
    
    # Generate merchant_id if not provided
    merchant_id = get('merchant_id')
    if not merchant_id:
        merchant_id = f"merchant_csv_{row_idx}"
    
    # Amount with currency conversion if needed
    amount = float(get('amount', 0))
    currency = get('currency', 'INR')
    if currency != 'INR':
        # Simple conversion (would need real FX in production)
        if currency == 'USD':
            amount = round(amount * 83, 2)
        elif currency == 'EUR':
            amount = round(amount * 90, 2)
        elif currency == 'GBP':
            amount = round(amount * 105, 2)
        currency = 'INR'
    
    # Channel
    channel = get('channel', 'POS').upper()
    if channel not in ('POS', 'ECOM', 'ATM', 'UPI'):
        channel = 'POS'
    
    # MCC
    mcc = str(get('mcc', '5411'))
    if not mcc.isdigit() or len(mcc) != 4:
        mcc = '5411'
    
    # Country
    country = str(get('country', 'IN')).upper()[:2]
    if len(country) != 2 or not country.isalpha():
        country = 'IN'
    
    # Timestamp
    timestamp = parse_timestamp(get('timestamp'), datetime.now(timezone.utc))
    
    return TransactionInput(
        id=str(get('id', f"csv_{row_idx}")),
        card_token=card_token,
        amount=amount,
        currency=currency,
        merchant_id=merchant_id,
        mcc=mcc,
        channel=channel,
        country=country,
        device_id=device_id,
        timestamp=timestamp.isoformat()
    )


def load_to_database(df, db_path, mapping, batch_size=1000, limit=None):
    """Load transactions into ShieldPay database."""
    if limit:
        df = df.head(limit)
    
    print(f"Initializing database at {db_path}...")
    store = Store(db_path)
    store.initialize()
    
    from datetime import timedelta
    
    print(f"Processing {len(df)} transactions...")
    success = 0
    failed = 0
    
    for i in range(0, len(df), batch_size):
        batch = df.iloc[i:i+batch_size]
        with store.session(write=True) as db:
            for idx, row in batch.iterrows():
                try:
                    tx = map_row(row, mapping, idx)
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
                    print(f"Error processing row {idx}: {e}")
                    failed += 1
        
        if (i // batch_size + 1) % 10 == 0:
            print(f"  Processed {min(i + batch_size, len(df))} / {len(df)} (success: {success}, failed: {failed})")
    
    print(f"Done! Success: {success}, Failed: {failed}")
    return success, failed


def main():
    parser = argparse.ArgumentParser(description="Load CSV dataset into ShieldPay")
    parser.add_argument("csv_file", help="Path to CSV file")
    parser.add_argument("--mapping", help="JSON file with column mapping")
    parser.add_argument("--limit", type=int, help="Limit number of rows to process")
    parser.add_argument("--db", default="backend/data/fraud.db", help="Database path")
    parser.add_argument("--batch-size", type=int, default=1000, help="Batch size for DB inserts")
    parser.add_argument("--sample-mapping", action="store_true", help="Print sample mapping JSON and exit")
    
    args = parser.parse_args()
    
    if args.sample_mapping:
        print(json.dumps(DEFAULT_MAPPING, indent=2))
        return
    
    if not os.path.exists(args.csv_file):
        print(f"Error: File not found: {args.csv_file}")
        sys.exit(1)
    
    mapping = load_mapping(args.mapping)
    print(f"Loading CSV: {args.csv_file}")
    print(f"Using mapping: {json.dumps(mapping, indent=2)}")
    
    df = pd.read_csv(args.csv_file)
    print(f"Loaded {len(df)} rows, columns: {list(df.columns)}")
    
    load_to_database(df, args.db, mapping, args.batch_size, args.limit)


if __name__ == "__main__":
    main()