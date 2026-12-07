#!/usr/bin/env python3
"""
Load IEEE-CIS Fraud Detection dataset and convert to ShieldPay transaction format.

Dataset: https://www.kaggle.com/c/ieee-fraud-detection/data
Expected files: train_transaction.csv, train_identity.csv (optional)
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
import uuid
import os
import sys
import json
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.schemas import TransactionInput
from backend.app import create_app
from backend.storage import Store, canonical, digest, utcnow


# Feature mapping from IEEE-CIS to ShieldPay
CHANNEL_MAP = {
    'W': 'ECOM',    # Web
    'M': 'POS',     # Mobile
    'C': 'POS',     # Card present (assume POS)
    'R': 'ECOM',    # Recurring (online)
}

COUNTRY_MAP = {
    'us': 'US', 'gb': 'GB', 'ca': 'CA', 'au': 'AU', 'fr': 'FR', 'de': 'DE',
    'in': 'IN', 'jp': 'JP', 'cn': 'CN', 'br': 'BR', 'mx': 'MX', 'es': 'ES',
    'it': 'IT', 'nl': 'NL', 'ru': 'RU', 'kr': 'KR', 'sg': 'SG', 'hk': 'HK',
}

MCC_MAP = {
    'H': '5411',    # Grocery
    'S': '5812',    # Restaurants
    'R': '7995',    # Gambling
    'C': '6051',    # Quasi-cash
    'W': '6011',    # ATM/Cash
}


def load_ieee_cis(transaction_path, identity_path=None, limit=None):
    """Load and merge IEEE-CIS transaction and identity data."""
    print(f"Loading transactions from {transaction_path}...")
    tx_df = pd.read_csv(transaction_path)
    
    if identity_path and os.path.exists(identity_path):
        print(f"Loading identity from {identity_path}...")
        id_df = pd.read_csv(identity_path)
        df = tx_df.merge(id_df, on='TransactionID', how='left')
    else:
        df = tx_df
    
    if limit:
        df = df.head(limit)
    
    print(f"Loaded {len(df)} transactions")
    return df


def map_to_shieldpay(row, base_time=None):
    """Map IEEE-CIS row to ShieldPay TransactionInput."""
    if base_time is None:
        base_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    
    # Create deterministic card_token from card features
    card_parts = []
    for c in ['card1', 'card2', 'card3', 'card4', 'card5', 'card6']:
        if pd.notna(row.get(c)):
            card_parts.append(str(int(row[c])))
    card_token = "tok_" + "_".join(card_parts) if card_parts else f"tok_ieee_{row['TransactionID']}"
    
    # Map ProductCD to MCC
    product_cd = str(row.get('ProductCD', 'H')).upper()
    mcc = MCC_MAP.get(product_cd, '5411')
    
    # Map channel (use card4 as proxy for channel type)
    card4 = str(row.get('card4', '')).strip().upper()
    channel = CHANNEL_MAP.get(card4, 'POS')
    
    # Map country from email domain or addr1
    country = 'US'  # default
    for field in ['P_emaildomain', 'R_emaildomain']:
        if pd.notna(row.get(field)):
            domain = str(row[field]).lower()
            for tld, ctry in COUNTRY_MAP.items():
                if domain.endswith(tld):
                    country = ctry
                    break
    
    # Device ID from DeviceInfo or DeviceType
    device_info = str(row.get('DeviceInfo', '')).replace(' ', '_')[:50]
    device_type = str(row.get('DeviceType', 'mobile'))
    device_id = f"device_ieee_{device_type}_{device_info}" if device_info else f"device_ieee_{row['TransactionID']}"
    
    # Merchant ID from card acceptor or product
    merchant_id = f"merchant_ieee_{product_cd}_{int(row.get('card1', 0))}"
    
    # Amount in INR (convert from USD assuming 1 USD = 83 INR)
    amount_usd = float(row['TransactionAmt'])
    amount_inr = round(amount_usd * 83, 2)
    
    # Timestamp from TransactionDT (seconds from reference date)
    ref_date = datetime(2017, 12, 1, tzinfo=timezone.utc)  # IEEE-CIS reference
    tx_time = ref_date + timedelta(seconds=int(row['TransactionDT']))
    # Ensure it's not in the future for our system
    if tx_time > datetime.now(timezone.utc):
        tx_time = base_time + timedelta(seconds=int(row['TransactionDT']) % 86400)
    
    return TransactionInput(
        id=f"ieee_{row['TransactionID']}",
        card_token=card_token,
        amount=amount_inr,
        currency="INR",
        merchant_id=merchant_id,
        mcc=mcc,
        channel=channel,
        country=country,
        device_id=device_id,
        timestamp=tx_time.isoformat()
    )


def load_to_database(df, db_path, batch_size=1000):
    """Load transactions into ShieldPay database."""
    print(f"Initializing database at {db_path}...")
    store = Store(db_path)
    store.initialize()
    
    app = create_app(db_path, api_key="")
    
    print(f"Processing {len(df)} transactions...")
    success = 0
    failed = 0
    
    for i in range(0, len(df), batch_size):
        batch = df.iloc[i:i+batch_size]
        with store.session(write=True) as db:
            for _, row in batch.iterrows():
                try:
                    tx = map_to_shieldpay(row)
                    tx_dict = tx.model_dump(mode="json")
                    tx_dict["id"] = tx_dict["id"] or f"txn_{uuid.uuid4().hex}"
                    fingerprint = digest(tx_dict)
                    tx_dict["timestamp"] = tx_dict["timestamp"] or utcnow()
                    
                    # Check for existing
                    existing = db.execute("SELECT * FROM transactions WHERE id=?", (tx_dict["id"],)).fetchone()
                    if existing:
                        if existing["fingerprint"] != fingerprint:
                            print(f"Conflict: {tx_dict['id']}")
                            failed += 1
                            continue
                        continue
                    
                    # Score the transaction (simplified - use engine directly)
                    from backend.engine import score_transaction, seeded_rules
                    
                    # Get history for this card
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
                    print(f"Error processing row {row.get('TransactionID', i)}: {e}")
                    failed += 1
        
        if (i // batch_size + 1) % 10 == 0:
            print(f"  Processed {i + len(batch)} / {len(df)} (success: {success}, failed: {failed})")
    
    print(f"Done! Success: {success}, Failed: {failed}")
    return success, failed


if __name__ == "__main__":
    import json
    from datetime import timedelta
    
    # Usage: python load_ieee_cis.py <train_transaction.csv> [train_identity.csv] [limit] [output_db]
    if len(sys.argv) < 2:
        print("Usage: python load_ieee_cis.py <train_transaction.csv> [train_identity.csv] [limit] [output_db]")
        print("Example: python load_ieee_cis.py data/train_transaction.csv data/train_identity.csv 10000 backend/data/fraud.db")
        sys.exit(1)
    
    transaction_path = sys.argv[1]
    identity_path = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].isdigit() else None
    limit = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else (int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else None)
    db_path = sys.argv[3] if len(sys.argv) > 3 and not sys.argv[3].isdigit() else (sys.argv[4] if len(sys.argv) > 4 else "backend/data/fraud.db")
    
    df = load_ieee_cis(transaction_path, identity_path, limit)
    load_to_database(df, db_path)