"""Ingestion-owned SQLite receipts. No access to the decision database."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

from backend.storage import canonical, digest, utcnow


class ReceiptConflict(ValueError):
    pass


class Receipts:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def session(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def initialize(self):
        with self.session() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS receipts (
                    id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, payload TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending', result TEXT, response_code INTEGER,
                    attempts INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS receipts_pending ON receipts(status,updated_at);
            """)

    def accept(self, body):
        transaction = body.model_dump(mode="json")
        transaction["id"] = transaction["id"] or "txn_" + uuid.uuid4().hex
        fingerprint = digest(transaction)
        # Freeze event time at receipt, not at a potentially delayed retry.
        transaction["timestamp"] = transaction["timestamp"] or utcnow()
        now = utcnow()
        with self.session() as db:
            db.execute("INSERT OR IGNORE INTO receipts(id,fingerprint,payload,created_at,updated_at) VALUES (?,?,?,?,?)",
                       (transaction["id"], fingerprint, canonical(transaction), now, now))
            row = db.execute("SELECT * FROM receipts WHERE id=?", (transaction["id"],)).fetchone()
            if row["fingerprint"] != fingerprint:
                raise ReceiptConflict("Transaction ID already received with a different payload")
            return dict(row)

    def get(self, identifier):
        with self.session() as db:
            row = db.execute("SELECT * FROM receipts WHERE id=?", (identifier,)).fetchone()
            return dict(row) if row else None

    def finish(self, identifier, code, result):
        with self.session() as db:
            # A timeout/retry must never overwrite an already completed receipt.
            db.execute("UPDATE receipts SET status=?,response_code=?,result=?,updated_at=? WHERE id=? AND status='pending'",
                       ("completed" if code == 200 else "rejected", code, canonical(result), utcnow(), identifier))

    def attempted(self, identifier):
        with self.session() as db:
            db.execute("UPDATE receipts SET attempts=attempts+1,updated_at=? WHERE id=? AND status='pending'",
                       (utcnow(), identifier))

    def pending(self):
        with self.session() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM receipts WHERE status='pending' ORDER BY updated_at LIMIT 20")]

    def counts(self):
        with self.session() as db:
            return dict(db.execute("SELECT status,count(*) FROM receipts GROUP BY status").fetchall())


def public_receipt(row):
    result = {"transaction_id": row["id"], "status": row["status"], "attempts": row["attempts"],
              "created_at": row["created_at"], "updated_at": row["updated_at"],
              "status_url": "/api/v1/receipts/" + row["id"]}
    if row["result"]:
        result["result"] = json.loads(row["result"])
    return result
