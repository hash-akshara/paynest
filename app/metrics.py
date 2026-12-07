"""Aggregations for the ops dashboard, computed from the traces table."""
from __future__ import annotations

import json
import statistics

from app.db import init_ops_db, ops_db


def load_traces(run_tag: str | None = None) -> list[dict]:
    init_ops_db()
    q, args = "SELECT * FROM traces", []
    if run_tag:
        q += " WHERE run_tag = ?"
        args.append(run_tag)
    with ops_db() as con:
        rows = [dict(r) for r in con.execute(q + " ORDER BY created_at", args)]
    for r in rows:
        r["spans"] = json.loads(r.pop("spans_json"))
        r.pop("result_json", None)
    return rows


def run_tags() -> list[str]:
    init_ops_db()
    with ops_db() as con:
        return [r[0] for r in con.execute("SELECT run_tag FROM traces GROUP BY run_tag ORDER BY MAX(created_at) DESC")]


def summary(run_tag: str | None = None) -> dict:
    rows = load_traces(run_tag)
    if not rows:
        return {"tickets": 0}
    n = len(rows)
    lat = sorted(r["latency_ms"] for r in rows)
    agent_lat: dict[str, list[float]] = {}
    agent_tps: dict[str, list[float]] = {}
    for r in rows:
        per: dict[str, float] = {}
        for s in r["spans"]:
            per[s["agent"]] = per.get(s["agent"], 0) + s["latency_ms"]
            if s.get("tokens_per_sec"):
                agent_tps.setdefault(s["agent"], []).append(s["tokens_per_sec"])
        for a, v in per.items():
            agent_lat.setdefault(a, []).append(v)
    tout = sum(r["tokens_out"] for r in rows)
    llm_ms = sum(s.get("llm_latency_ms", 0) for r in rows for s in r["spans"])
    return {
        "tickets": n,
        "auto_resolved": sum(not r["escalated"] for r in rows),
        "escalated": sum(r["escalated"] for r in rows),
        "escalation_rate": round(sum(r["escalated"] for r in rows) / n, 3),
        "cost_per_ticket_usd": round(statistics.mean(r["cost_usd"] for r in rows), 6),
        "total_cost_usd": round(sum(r["cost_usd"] for r in rows), 4),
        "avg_tokens_in": round(statistics.mean(r["tokens_in"] for r in rows)),
        "avg_tokens_out": round(statistics.mean(r["tokens_out"] for r in rows)),
        "tokens_per_sec": round(tout / (llm_ms / 1000), 1) if llm_ms else 0.0,
        "latency_p50_ms": round(lat[n // 2], 1),
        "latency_p95_ms": round(lat[min(n - 1, int(n * 0.95))], 1),
        "avg_latency_by_agent_ms": {a: round(statistics.mean(v), 2) for a, v in agent_lat.items()},
        "reviewer_retries_total": sum(r["reviewer_retries"] for r in rows),
        "simulated_usage": any(r["simulated_usage"] for r in rows),
    }
