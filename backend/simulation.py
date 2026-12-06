"""Shared synthetic inputs; each runtime submits them through its normal path."""

import uuid
from datetime import datetime, timedelta, timezone

from .schemas import TransactionInput


def payments(scenario):
    batch = uuid.uuid4().hex[:12]
    count = {"normal": 3, "velocity": 12, "high_value": 3, "fraud_ring": 8}[scenario]
    now = datetime.now(timezone.utc)
    for index in range(count):
        ring, high = scenario == "fraud_ring", scenario == "high_value"
        yield TransactionInput(
            id=f"sim_{batch}_{index}",
            card_token=f"tok_sim_{batch}_{index if ring or scenario == 'normal' else 'card'}",
            amount=([30000, 150000, 600000][index] if high else 18000 if ring else 450 + index * 25),
            merchant_id="merchant_sim_gaming" if ring else "merchant_sim_retail",
            mcc="7995" if ring else "5411", channel="ECOM" if ring or high else "POS",
            country="US" if ring else "IN",
            device_id=f"device_sim_{batch}_{'shared' if ring or scenario == 'velocity' or high else index}",
            timestamp=now - timedelta(seconds=(count - index - 1) * 2))
