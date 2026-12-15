"""FastAPI backend (deployed to Cloud Run).

  POST /tickets/resolve      run the agent pipeline on a ticket
  GET  /tickets              tickets in the (synthetic) helpdesk
  GET  /traces, /traces/{id} per-ticket trace with every agent span
  GET  /metrics/summary      ops KPIs: auto-resolved vs escalated, cost/ticket, latency, tokens/sec
  GET  /escalations          the human queue
  GET  /eval/latest          latest eval report
Set API_KEY to require an `X-API-Key` header (the Streamlit UI sends it).
"""
from __future__ import annotations

import hmac
import json
import os

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from app.config import ROOT, settings
from app.db import core_db, init_ops_db, ops_db
from app.metrics import summary
from app.orchestrator import handle_ticket

app = FastAPI(title="PayNest Support Agents", version="1.0")
API_KEY = os.environ.get("API_KEY", "").strip()


def auth(x_api_key: str | None = Header(default=None)) -> None:
    if API_KEY and not hmac.compare_digest(x_api_key or "", API_KEY):
        raise HTTPException(status_code=401, detail="invalid API key")


class ResolveRequest(BaseModel):
    ticket_id: str | None = None
    user_id: str | None = Field(None, description="Required when ticket_id is not an existing ticket")
    text: str | None = None
    enable_reviewer: bool | None = None


@app.on_event("startup")
def _startup() -> None:
    init_ops_db()


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "provider": settings.llm_provider, "model": settings.model}


@app.get("/tickets", dependencies=[Depends(auth)])
def tickets(limit: int = 100) -> list[dict]:
    with core_db() as con:
        return [dict(r) for r in con.execute("SELECT * FROM tickets ORDER BY ticket_id LIMIT ?", (limit,))]


@app.post("/tickets/resolve", dependencies=[Depends(auth)])
def resolve(req: ResolveRequest) -> dict:
    row = None
    if req.ticket_id:
        with core_db() as con:
            row = con.execute("SELECT * FROM tickets WHERE ticket_id = ?", (req.ticket_id,)).fetchone()
    if row:
        # The customer identity always comes from the ticket record, never from the caller.
        user_id, text, tid = row["user_id"], req.text or row["body"], row["ticket_id"]
    else:
        if not (req.user_id and req.text):
            raise HTTPException(400, "user_id and text are required for a new ticket")
        user_id, text, tid = req.user_id, req.text, req.ticket_id or "ADHOC"
    with core_db() as con:
        if not con.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,)).fetchone():
            raise HTTPException(404, f"unknown user {user_id}")
    r = handle_ticket(tid, user_id, text, enable_reviewer=req.enable_reviewer)
    return r


@app.get("/traces", dependencies=[Depends(auth)])
def traces(run_tag: str | None = None, limit: int = 200) -> list[dict]:
    q = ("SELECT trace_id, run_tag, ticket_id, user_id, created_at, category, decision, policy_id, escalated, "
         "escalation_reasons, confidence, reviewer_retries, tokens_in, tokens_out, cost_usd, latency_ms, simulated_usage FROM traces")
    args: list = []
    if run_tag:
        q += " WHERE run_tag = ?"
        args.append(run_tag)
    with ops_db() as con:
        return [dict(r) for r in con.execute(q + " ORDER BY created_at DESC LIMIT ?", (*args, limit))]


@app.get("/traces/{trace_id}", dependencies=[Depends(auth)])
def trace(trace_id: str) -> dict:
    with ops_db() as con:
        r = con.execute("SELECT * FROM traces WHERE trace_id = ?", (trace_id,)).fetchone()
    if not r:
        raise HTTPException(404, "trace not found")
    return {**json.loads(r["result_json"]), "spans": json.loads(r["spans_json"])}


@app.get("/metrics/summary", dependencies=[Depends(auth)])
def metrics(run_tag: str | None = None) -> dict:
    return summary(run_tag)


@app.get("/escalations", dependencies=[Depends(auth)])
def escalations(status: str = "OPEN") -> list[dict]:
    with ops_db() as con:
        return [dict(r) for r in con.execute(
            "SELECT * FROM escalation_queue WHERE status = ? ORDER BY id DESC LIMIT 200", (status,))]


@app.get("/eval/latest", dependencies=[Depends(auth)])
def eval_latest() -> dict:
    files = sorted((ROOT / "eval" / "results").glob("*.json"), key=lambda p: p.stat().st_mtime)
    if not files:
        raise HTTPException(404, "no eval results yet")
    return json.loads(files[-1].read_text())
