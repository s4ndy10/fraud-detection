"""Explainable rules, statistical deviations and local device relationships."""

import math
import statistics
from datetime import datetime


def leaf(field, op, value):
    return {"field": field, "op": op, "value": value}


def seeded_rules():
    specs = [
        ("Rapid burst: 3 in one minute", "velocity", 160, False, leaf("count_1m", "gte", 3)),
        ("Five transactions in five minutes", "velocity", 200, False, leaf("count_5m", "gte", 5)),
        ("Ten transactions in one hour", "velocity", 180, False, leaf("count_1h", "gte", 10)),
        ("Daily frequency over 25", "velocity", 160, False, leaf("count_24h", "gte", 25)),
        ("Hourly spend over INR 100000", "velocity", 180, False, leaf("spend_1h", "gte", 100000)),
        ("Amount at least INR 25000", "amount", 140, False, leaf("amount", "gte", 25000)),
        ("Amount at least INR 100000", "amount", 240, False, leaf("amount", "gte", 100000)),
        ("Extreme amount at least INR 500000", "amount", 300, False, leaf("amount", "gte", 500000)),
        ("Cross-border transaction", "geo", 100, False, leaf("cross_border", "eq", True)),
        ("New country for known card", "geo", 120, False, leaf("new_country", "eq", True)),
        ("Country change within one hour", "geo", 240, False, {"all": [leaf("country_changed", "eq", True), leaf("minutes_since_previous", "lt", 60)]}),
        ("Gambling merchant category", "mcc", 200, False, leaf("mcc", "eq", "7995")),
        ("Quasi-cash merchant category", "mcc", 160, False, leaf("mcc", "eq", "6051")),
        ("High-value cash withdrawal", "mcc", 140, False, {"all": [leaf("mcc", "eq", "6011"), leaf("amount", "gte", 20000)]}),
        ("Synthetic card watchlist", "watchlist", 1000, True, leaf("card_token", "eq", "tok_watchlisted_demo")),
        ("Synthetic merchant watchlist", "watchlist", 1000, True, leaf("merchant_id", "eq", "merchant_watchlist_demo")),
        ("New merchant after established history", "behavioral", 80, False, {"all": [leaf("history_count", "gte", 3), leaf("new_merchant", "eq", True)]}),
        ("Overnight established-card activity", "behavioral", 80, False, {"all": [leaf("history_count", "gte", 3), leaf("hour", "lt", 5)]}),
        ("Device shared by at least three cards", "device", 200, False, leaf("device_card_count", "gte", 3)),
        ("New device after established history", "device", 100, False, {"all": [leaf("history_count", "gte", 3), leaf("new_device", "eq", True)]}),
    ]
    return [{"id": f"rule_{i:02d}", "name": name, "category": category, "weight": weight,
             "block": block, "enabled": True, "conditions": conditions, "version": 1}
            for i, (name, category, weight, block, conditions) in enumerate(specs, 1)]


def matches(condition, features):
    if "all" in condition:
        return all(matches(child, features) for child in condition["all"])
    if "any" in condition:
        return any(matches(child, features) for child in condition["any"])
    if "not" in condition:
        return not matches(condition["not"], features)
    left, right, op = features[condition["field"]], condition["value"], condition["op"]
    if op == "eq":
        return left == right
    if op == "ne":
        return left != right
    if op == "gt":
        return left > right
    if op == "gte":
        return left >= right
    if op == "lt":
        return left < right
    if op == "lte":
        return left <= right
    if op == "in":
        return left in right
    return left not in right


def action_for(score, blocked=False):
    if blocked or score >= 800:
        return "decline"
    if score >= 600:
        return "review"
    if score >= 200:
        return "step_up"
    return "approve"


def score_transaction(transaction, history, device_cards, fraud_neighbors, rules):
    now = datetime.fromisoformat(transaction["timestamp"])
    ages = [(now - datetime.fromisoformat(item["timestamp"])).total_seconds() for item in history]
    amounts = [item["amount"] for item in history]
    mean = statistics.mean(amounts) if amounts else 0
    std = statistics.pstdev(amounts) if len(amounts) > 1 else 0
    # A floor keeps a constant or tiny baseline from yielding infinite deviations.
    zscore = max(0, (transaction["amount"] - mean) / max(std, mean * 0.1, 100)) if len(amounts) >= 5 else 0
    previous = history[-1] if history else None
    features = {**transaction, "history_count": len(history), "hour": now.hour,
                "amount_zscore": round(zscore, 4), "device_card_count": len(device_cards | {transaction["card_token"]}),
                "fraud_neighbors": fraud_neighbors, "cross_border": transaction["country"] != "IN",
                "new_country": bool(history) and transaction["country"] not in {item["country"] for item in history},
                "country_changed": bool(previous) and previous["country"] != transaction["country"],
                "minutes_since_previous": ages[-1] / 60 if history else 1e12,
                "new_merchant": bool(history) and transaction["merchant_id"] not in {item["merchant_id"] for item in history},
                "new_device": bool(history) and transaction["device_id"] not in {item["device_id"] for item in history},
                "spend_1h": round(transaction["amount"] + sum(item["amount"] for item, age in zip(history, ages) if age <= 3600), 2)}
    for name, seconds in [("1m", 60), ("5m", 300), ("1h", 3600), ("24h", 86400)]:
        features[f"count_{name}"] = 1 + sum(age <= seconds for age in ages)
    matched, signals = [], []
    for rule in rules:
        if rule["enabled"] and matches(rule["conditions"], features):
            matched.append({key: rule[key] for key in ("id", "name", "version", "block")} | {"score": rule["weight"]})
            signals.append({"name": rule["name"], "category": rule["category"], "score": rule["weight"],
                            "detail": {"rule_id": rule["id"], "version": rule["version"], "conditions": rule["conditions"]}})
    anomaly = min(180, int(max(0, zscore - 2) * 30))
    graph = min(220, max(0, features["device_card_count"] - 1) * 40 + fraud_neighbors * 100)
    if anomaly:
        signals.append({"name": "Amount deviation from card history", "category": "statistical", "score": anomaly,
                        "detail": {"zscore": round(zscore, 4), "baseline_samples": len(amounts)}})
    if graph:
        signals.append({"name": "Shared-device relationships", "category": "graph", "score": graph,
                        "detail": {"device_card_count": features["device_card_count"], "confirmed_fraud_neighbors": fraud_neighbors}})
    raw_score = sum(signal["score"] for signal in signals)
    score = min(1000, raw_score)
    blocked = any(rule["block"] for rule in matched)
    return {"score": score, "raw_score": raw_score, "action": action_for(score, blocked), "blocked": blocked,
            "signals": signals, "rule_matches": matched, "features": features,
            "thresholds": {"step_up": 200, "review": 600, "decline": 800},
            "model": {"kind": "statistical_baseline", "trained": False, "minimum_samples": 5,
                      "baseline_samples": len(amounts), "mean_amount": round(mean, 2), "std_amount": round(std, 2)},
            "scoring": {"method": "additive weighted contributions capped at 1000", "statistical_cap": 180, "graph_cap": 220,
                        "history_window_days": 30, "time_basis": "event timestamp, UTC; no future history"}}
