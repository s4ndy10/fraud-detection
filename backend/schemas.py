"""Strict input contracts; payment credentials are never accepted."""

import math
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


NUMERIC_FIELDS = {
    "amount", "count_1m", "count_5m", "count_1h", "count_24h", "spend_1h",
    "history_count", "minutes_since_previous", "device_card_count", "fraud_neighbors",
    "hour", "amount_zscore",
}
BOOLEAN_FIELDS = {"cross_border", "new_country", "country_changed", "new_merchant", "new_device"}
TEXT_FIELDS = {"card_token", "merchant_id", "mcc", "channel", "country", "device_id", "currency"}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class TransactionInput(StrictModel):
    id: str | None = Field(default=None, min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    card_token: str = Field(pattern=r"^tok_[A-Za-z0-9_-]{6,80}$")
    amount: float = Field(gt=0, le=1_000_000_000)
    currency: Literal["INR"] = "INR"
    merchant_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    mcc: str = Field(pattern=r"^\d{4}$")
    channel: Literal["POS", "ECOM", "ATM", "UPI"]
    country: str = Field(pattern=r"^[A-Za-z]{2}$")
    device_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    timestamp: datetime | None = None

    @field_validator("card_token")
    @classmethod
    def token_not_pan(cls, value):
        if re.search(r"\d{12,}", value):
            raise ValueError("Use an opaque tok_ identifier, never a PAN or payment credential")
        return value

    @field_validator("amount")
    @classmethod
    def major_units(cls, value):
        if Decimal(str(value)) * 100 != (Decimal(str(value)) * 100).to_integral_value():
            raise ValueError("Amount is INR major units with at most two decimal places")
        return value

    @field_validator("country")
    @classmethod
    def normalize_country(cls, value):
        return value.upper()

    @field_validator("timestamp")
    @classmethod
    def aware_timestamp(cls, value):
        if value is not None:
            if value.tzinfo is None:
                raise ValueError("timestamp must include a timezone")
            if value < datetime(1970, 1, 1, tzinfo=timezone.utc):
                raise ValueError("timestamp must be on or after 1970-01-01")
            if value > datetime.now(timezone.utc) + timedelta(minutes=5):
                raise ValueError("timestamp must not be more than five minutes in the future")
            return value.astimezone(timezone.utc)
        return value


def validate_conditions(node, depth=0, budget=None):
    budget = [100] if budget is None else budget
    budget[0] -= 1
    if depth > 8 or budget[0] < 0 or not isinstance(node, dict):
        raise ValueError("Conditions must be objects with depth <= 8 and <= 100 nodes")
    if set(node) in ({"all"}, {"any"}):
        children = next(iter(node.values()))
        if not isinstance(children, list) or not children:
            raise ValueError("all/any require a nonempty condition list")
        for child in children:
            validate_conditions(child, depth + 1, budget)
    elif set(node) == {"not"}:
        validate_conditions(node["not"], depth + 1, budget)
    elif set(node) == {"field", "op", "value"}:
        field, op, value = node["field"], node["op"], node["value"]
        if not isinstance(field, str) or field not in NUMERIC_FIELDS | BOOLEAN_FIELDS | TEXT_FIELDS:
            raise ValueError("Unknown condition field")
        if op not in ("eq", "ne", "gt", "gte", "lt", "lte", "in", "not_in"):
            raise ValueError("Unknown condition operator")
        if op in ("gt", "gte", "lt", "lte") and field not in NUMERIC_FIELDS:
            raise ValueError("Ordering operators require numeric fields")
        values = value if op in ("in", "not_in") else [value]
        if not isinstance(values, list) or not values or len(values) > 100:
            raise ValueError("Membership operators require 1..100 values")
        for item in values:
            if field in NUMERIC_FIELDS and (type(item) not in (int, float) or not math.isfinite(item)):
                raise ValueError("Numeric field requires finite numbers")
            if field in BOOLEAN_FIELDS and not isinstance(item, bool):
                raise ValueError("Boolean field requires boolean values")
            if field in TEXT_FIELDS and (not isinstance(item, str) or len(item) > 100):
                raise ValueError("Text field requires strings of at most 100 characters")
    else:
        raise ValueError("Use all, any, not, or a field/op/value condition")
    return node


class RuleInput(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    category: Literal["velocity", "amount", "geo", "mcc", "watchlist", "behavioral", "device"]
    enabled: bool = True
    weight: int = Field(ge=0, le=1000)
    block: bool = False
    conditions: dict
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("conditions")
    @classmethod
    def valid_conditions(cls, value):
        return validate_conditions(value)


class CaseDecision(StrictModel):
    decision: Literal["confirmed_fraud", "false_positive", "escalate"]
    notes: str = Field(min_length=1, max_length=4000)

    @field_validator("notes")
    @classmethod
    def nonblank_notes(cls, value):
        if not value.strip():
            raise ValueError("notes must not be blank")
        return value.strip()


class SimulationInput(StrictModel):
    scenario: Literal["normal", "velocity", "high_value", "fraud_ring", "dataset"] = "dataset"
    count: int = Field(default=25, ge=1, le=25)
