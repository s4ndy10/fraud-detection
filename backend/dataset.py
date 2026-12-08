"""Replay a checked-in PaySim excerpt; never generate replacement dataset rows."""

import csv
import hashlib
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .schemas import TransactionInput

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "samples/paysim.csv"


def rows():
    path = Path(os.environ.get("FRAUD_DATASET_PATH", DEFAULT_PATH))
    with path.open(newline="") as source:
        result = list(csv.DictReader(source))
    if not result:
        raise ValueError("PaySim CSV is empty")
    return result


def replay(row, index, cycle):
    """Missing payment features use explicit demo placeholders, not inferred facts."""
    account = hashlib.sha256(row["nameOrig"].encode()).hexdigest()[:16]
    payment = TransactionInput(
        id="paysim_" + uuid.uuid4().hex,
        card_token=f"tok_ps_{cycle}_{account}",
        amount=row["amount"], currency="INR",
        merchant_id="recipient_" + row["nameDest"],
        mcc="0000", channel="UPI", country="IN",
        device_id=f"unobserved_{cycle}_{account}",
        timestamp=datetime.now(timezone.utc),
    )
    source = {"name": "PaySim", "row": index, "step": int(row["step"]),
              "type": row["type"], "is_fraud": int(row["isFraud"]),
              "original_amount": row["amount"],
              "adaptation": "INR demo units (no FX); IN/UPI/0000 placeholders; device unobserved"}
    return payment, source
