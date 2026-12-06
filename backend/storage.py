"""SQLite persistence and a local tamper-evident (not tamper-proof) audit chain."""

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .engine import seeded_rules


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class Store:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)

    def connect(self):
        connection = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=30000")
        return connection

    @contextmanager
    def session(self, write=False):
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self):
        connection = self.connect()
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS transactions (
                    id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, card_token TEXT NOT NULL,
                    device_id TEXT NOT NULL, timestamp TEXT NOT NULL, payload TEXT NOT NULL,
                    decision TEXT NOT NULL, case_id TEXT
                );
                CREATE INDEX IF NOT EXISTS transactions_card_time ON transactions(card_token,timestamp);
                CREATE INDEX IF NOT EXISTS transactions_device_time ON transactions(device_id,timestamp);
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY, transaction_id TEXT NOT NULL UNIQUE REFERENCES transactions(id),
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rules (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS rule_versions (
                    rule_id TEXT NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL,
                    PRIMARY KEY(rule_id,version)
                );
                CREATE TABLE IF NOT EXISTS audit (
                    sequence INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, event TEXT NOT NULL,
                    entity_id TEXT NOT NULL, payload TEXT NOT NULL, previous_hash TEXT NOT NULL, hash TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS outbox (
                    event_id TEXT PRIMARY KEY, topic TEXT NOT NULL, partition_key TEXT NOT NULL,
                    payload TEXT NOT NULL, published_at TEXT
                );
            """)
        finally:
            connection.close()
        with self.session(write=True) as db:
            if not db.execute("SELECT 1 FROM metadata WHERE key='seeded'").fetchone():
                for rule in seeded_rules():
                    db.execute("INSERT INTO rules VALUES (?,?)", (rule["id"], canonical(rule)))
                    db.execute("INSERT INTO rule_versions VALUES (?,?,?)", (rule["id"], 1, canonical(rule)))
                self.audit(db, "rules.seeded", "rules", {"rules": seeded_rules()})
                db.execute("INSERT INTO metadata VALUES ('seeded','1')")

    def audit(self, db, event, entity_id, payload):
        previous = db.execute("SELECT sequence,hash FROM audit ORDER BY sequence DESC LIMIT 1").fetchone()
        record = {"sequence": previous["sequence"] + 1 if previous else 1, "timestamp": utcnow(),
                  "event": event, "entity_id": entity_id, "payload": payload,
                  "previous_hash": previous["hash"] if previous else "0" * 64}
        record["hash"] = digest(record)
        db.execute("INSERT INTO audit VALUES (?,?,?,?,?,?,?)", (record["sequence"], record["timestamp"], event,
                   entity_id, canonical(payload), record["previous_hash"], record["hash"]))
        db.execute("INSERT INTO metadata VALUES ('audit_head',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                   (canonical({"sequence": record["sequence"], "hash": record["hash"]}),))
        return record

    def verify(self, db):
        previous, checked = "0" * 64, 0
        for row in db.execute("SELECT * FROM audit ORDER BY sequence"):
            record = dict(row)
            try:
                record["payload"] = json.loads(record["payload"])
                actual_hash = record.pop("hash")
                valid = record["sequence"] == checked + 1 and record["previous_hash"] == previous and digest(record) == actual_hash
            except (ValueError, TypeError):
                valid = False
            if not valid:
                return {"valid": False, "checked": checked, "error": f"Audit integrity failure at sequence {row['sequence']}"}
            previous, checked = actual_hash, checked + 1
        head = db.execute("SELECT value FROM metadata WHERE key='audit_head'").fetchone()
        if head is None or head["value"] != canonical({"sequence": checked, "hash": previous}):
            return {"valid": False, "checked": checked, "error": "Audit head mismatch (possible tail truncation)"}
        return {"valid": True, "checked": checked, "error": None,
                "limitations": "Local hash chain detects edits, not a privileged attacker rewriting the entire chain and head; no external anchor."}
