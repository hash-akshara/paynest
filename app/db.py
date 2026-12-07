"""Data access. Two SQLite files:
  paynest.db  the (synthetic) core banking data the Transaction agent reads. Read-only for the agents.
  ops.db      what this system writes: traces, decision log, escalation queue.
In production paynest.db would be a read replica behind a service account with row-level access.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from app.config import ROOT, settings

OPS_DB = Path(os.environ.get("OPS_DB_PATH", str(ROOT / "data" / "ops.db")))


@contextmanager
def core_db():
    con = sqlite3.connect(f"file:{settings.db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        yield con
    finally:
        con.close()


@contextmanager
def ops_db():
    OPS_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(OPS_DB, timeout=30.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=5000")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init_ops_db() -> None:
    with ops_db() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript("""
        CREATE TABLE IF NOT EXISTS traces (
            trace_id TEXT PRIMARY KEY, run_tag TEXT, ticket_id TEXT, user_id TEXT, created_at TEXT,
            provider TEXT, model TEXT, reviewer_enabled INTEGER, category TEXT, decision TEXT, policy_id TEXT,
            escalated INTEGER, escalation_reasons TEXT, confidence REAL, reviewer_retries INTEGER,
            tokens_in INTEGER, tokens_out INTEGER, cost_usd REAL, latency_ms REAL, simulated_usage INTEGER,
            spans_json TEXT, result_json TEXT);
        CREATE INDEX IF NOT EXISTS idx_traces_run ON traces(run_tag, created_at);
        CREATE TABLE IF NOT EXISTS decision_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT, trace_id TEXT, ticket_id TEXT, created_at TEXT, decision TEXT,
            policy_id TEXT, escalated INTEGER, reasoning TEXT, guardrails TEXT);
        CREATE TABLE IF NOT EXISTS escalation_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT, trace_id TEXT, ticket_id TEXT, created_at TEXT, reasons TEXT,
            proposed_decision TEXT, amount_inr REAL, team TEXT, status TEXT DEFAULT 'OPEN', note TEXT);
        """)


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)
