"""Durable local queue for opt-in CAPTIA workers. One database per environment."""

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager


class LostLease(RuntimeError):
    """This attempt can no longer write to the job."""


class OperationQueue:
    def __init__(self, path, clock=time.time):
        self.path = path
        self.clock = clock
        with self.transaction() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS operation_jobs (
                    id TEXT PRIMARY KEY, engine TEXT NOT NULL, version TEXT NOT NULL,
                    operation_key TEXT UNIQUE NOT NULL, payload TEXT NOT NULL,
                    checkpoint TEXT, receipt TEXT, error TEXT,
                    status TEXT NOT NULL DEFAULT 'queued',
                    ready_at REAL NOT NULL, attempt INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL, lease TEXT, expires REAL,
                    external_started INTEGER NOT NULL DEFAULT 0
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS operation_dispatch
                ON operation_jobs (engine, version, status, ready_at)
            """)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def enqueue(self, engine, version, operation_key, payload, max_attempts=3):
        if not all((engine, version, operation_key)) or max_attempts < 1:
            raise ValueError("Job identity and a positive attempt limit are required")
        encoded = json.dumps(payload, sort_keys=True, allow_nan=False)
        with self.transaction() as db:
            db.execute("""
                INSERT INTO operation_jobs
                    (id, engine, version, operation_key, payload, ready_at, max_attempts)
                VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(operation_key) DO NOTHING
            """, (uuid.uuid4().hex, engine, version, operation_key, encoded,
                  self.clock(), max_attempts))
            row = db.execute(
                "SELECT * FROM operation_jobs WHERE operation_key = ?", (operation_key,)
            ).fetchone()
            if (row["engine"], row["payload"]) != (engine, encoded):
                raise ValueError("Operation key already belongs to a different operation")
            return row["id"]

    def recover(self):
        with self.transaction() as db:
            return self._recover(db, self.clock())

    @staticmethod
    def _recover(db, now):
        return db.execute("""
            UPDATE operation_jobs SET
                status = CASE WHEN external_started THEN 'review'
                              WHEN attempt >= max_attempts THEN 'failed' ELSE 'queued' END,
                ready_at = ? + min(300, 5 * (1 << min(attempt - 1, 6))),
                lease = NULL, expires = NULL, error = 'lease_expired'
            WHERE status = 'running' AND expires <= ?
        """, (now, now)).rowcount

    def claim(self, engine, version, concurrency=1, ttl=60):
        if concurrency < 1 or ttl <= 0:
            raise ValueError("Concurrency and lease duration must be positive")
        with self.transaction() as db:
            now = self.clock()
            self._recover(db, now)
            running = db.execute("""
                SELECT count(*) FROM operation_jobs WHERE engine = ? AND status = 'running'
            """, (engine,)).fetchone()[0]
            if running >= concurrency:
                return None
            row = db.execute("""
                SELECT id FROM operation_jobs
                WHERE engine = ? AND version = ? AND status = 'queued' AND ready_at <= ?
                ORDER BY ready_at, rowid LIMIT 1
            """, (engine, version, now)).fetchone()
            if row is None:
                return None
            job = db.execute("""
                UPDATE operation_jobs SET status = 'running', lease = ?, expires = ?,
                    attempt = attempt + 1
                WHERE id = ? RETURNING *
            """, (uuid.uuid4().hex, now + ttl, row["id"])).fetchone()
            return dict(job)

    def _owned(self, db, job_id, lease):
        now = self.clock()
        row = db.execute("""
            SELECT * FROM operation_jobs
            WHERE id = ? AND lease = ? AND status = 'running' AND expires > ?
        """, (job_id, lease, now)).fetchone()
        if row is None:
            raise LostLease(job_id)
        return row, now

    def heartbeat(self, job_id, lease, ttl=60):
        if ttl <= 0:
            raise ValueError("Lease duration must be positive")
        with self.transaction() as db:
            _, now = self._owned(db, job_id, lease)
            db.execute("UPDATE operation_jobs SET expires = ? WHERE id = ?", (now + ttl, job_id))

    def checkpoint(self, job_id, lease, value):
        with self.transaction() as db:
            self._owned(db, job_id, lease)
            db.execute("UPDATE operation_jobs SET checkpoint = ? WHERE id = ?",
                       (json.dumps(value, allow_nan=False), job_id))

    def begin_external(self, job_id, lease):
        """Commit the intent before calling a provider, once per operation."""
        with self.transaction() as db:
            row, _ = self._owned(db, job_id, lease)
            if row["external_started"]:
                raise ValueError("External operation already started")
            db.execute("UPDATE operation_jobs SET external_started = 1 WHERE id = ?", (job_id,))

    def complete(self, job_id, lease, receipt=None):
        with self.transaction() as db:
            row, _ = self._owned(db, job_id, lease)
            if row["external_started"] and not receipt:
                raise ValueError("External operation requires a receipt")
            db.execute("""
                UPDATE operation_jobs SET status = 'done', receipt = ?, error = NULL,
                    lease = NULL, expires = NULL WHERE id = ?
            """, (json.dumps(receipt, allow_nan=False), job_id))

    def fail(self, job_id, lease, error_code):
        with self.transaction() as db:
            row, now = self._owned(db, job_id, lease)
            status = "queued"
            if row["external_started"]:
                status = "review"
            elif row["attempt"] >= row["max_attempts"]:
                status = "failed"
            ready = now + min(300, 5 * 2 ** min(row["attempt"] - 1, 6))
            db.execute("""
                UPDATE operation_jobs SET status = ?, error = ?, ready_at = ?,
                    lease = NULL, expires = NULL WHERE id = ?
            """, (status, error_code, ready, job_id))

    def status(self, job_id):
        with self.transaction() as db:
            row = db.execute("""
                SELECT id, engine, version, status, attempt, error, receipt
                FROM operation_jobs WHERE id = ?
            """, (job_id,)).fetchone()
            return dict(row) if row else None
