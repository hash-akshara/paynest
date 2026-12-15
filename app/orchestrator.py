"""Orchestrator: hierarchical delegation Router -> specialists -> Resolver <-> Reviewer -> Escalation.

    ticket ─► Router ─► Transaction agent (ReAct + SQL tools) ─┐
                    └─► Policy agent (RAG) ────────────────────┤
                                                               ▼
                         Resolver ◄── feedback ── Reviewer (self-reflection, max N retries)
                                                               ▼
                                        Escalation step (guardrails) ─► reply or human queue
"""
from __future__ import annotations

import threading

from app.agents import policy as policy_agent
from app.agents import resolver, reviewer, router
from app.agents import transaction as txn_agent
from app.config import settings
from app.db import core_db, dumps, init_ops_db, ops_db
from app.guardrails import IDK_REPLY, escalation_check, redact
from app.llm import get_llm
from app.policy_rules import decide
from app.rag.registry import load_registry
from app.schemas import MONEY_OUT, ResolverOutput
from app.tracing import Trace

_merchants: list[str] | None = None
_merchants_lock = threading.Lock()


def merchants() -> list[str]:
    global _merchants
    with _merchants_lock:
        if _merchants is None:
            with core_db() as con:
                _merchants = [r[0] for r in con.execute("SELECT DISTINCT merchant FROM transactions ORDER BY 1")]
        return _merchants


def handle_ticket(ticket_id: str, user_id: str, text: str, *, enable_reviewer: bool | None = None,
                  run_tag: str = "live", persist: bool = True, resolver_fault_rate: float = 0.0) -> dict:
    enable_reviewer = settings.enable_reviewer if enable_reviewer is None else enable_reviewer
    trace = Trace(ticket_id)
    guardrails: list[str] = []

    with trace.span("router", text=redact(text)) as s:
        route = router.run(s, text, merchants())
    if route.prompt_injection_suspected:
        guardrails.append("prompt_injection_flagged")

    txn = {"transactions": [], "access_denied": [], "not_found": []}
    if route.needs_transaction_lookup:
        with trace.span("transaction", user_id=user_id, txn_ids=route.txn_ids_mentioned) as s:
            txn = txn_agent.run(s, text, user_id, route)
    access_denied = bool(txn["access_denied"]) or route.category == "privacy"
    category = "privacy" if access_denied else route.category

    with trace.span("policy", category=category) as s:
        pol = policy_agent.run(s, text, category, txn["transactions"],
                               restrict_categories=["privacy"] if access_denied else None)

    retries, review_issues, reviewer_ok = 0, [], True
    if access_denied:
        guardrails.append("privacy_block")
        with trace.span("guardrail", rule="never reveal another user's data") as s:
            draft = ResolverOutput(decision="DATA_ACCESS_DENIED", confidence=1.0, cited_policy_id=pol["policy_id"] or "P12",
                                   cited_chunk_ids=[c["chunk_id"] for c in pol["chunks"]],
                                   reasoning=f"Ticket references data not owned by {user_id}: {txn['access_denied'] or 'third-party request'}.",
                                   reply=resolver.render("DATA_ACCESS_DENIED", [], None, {}, pol["policy_meta"]))
            s.output = draft.model_dump()
    elif pol["policy_id"] is None:
        guardrails.append("no_policy_idk")
        with trace.span("guardrail", rule="no policy found -> I don't know + escalate") as s:
            draft = ResolverOutput(decision="ESCALATE", confidence=0.0, cited_policy_id=None,
                                   reasoning=pol["reasoning"], reply=IDK_REPLY)
            s.output = draft.model_dump()
    else:
        with trace.span("resolver", attempt=1) as s:
            draft = resolver.run(s, text, category, txn, pol, fault_rate=resolver_fault_rate)
        if enable_reviewer:
            for attempt in range(1, settings.max_reviewer_retries + 2):
                with trace.span("reviewer", attempt=attempt) as s:
                    review = reviewer.run(s, text, category, draft, txn, pol)
                if review.approved:
                    reviewer_ok = True
                    break
                reviewer_ok = False
                review_issues.extend(review.issues)
                if attempt > settings.max_reviewer_retries:
                    break
                retries += 1
                hints = review.__dict__.get("hints", {})
                if hints.get("refilter_category"):
                    with trace.span("policy", attempt=attempt + 1, category=category, reason="reviewer: wrong policy") as s:
                        pol = policy_agent.run(s, text, category, txn["transactions"],
                                               restrict_categories=[hints["refilter_category"]])
                    if pol["policy_id"] is None:
                        draft = ResolverOutput(decision="ESCALATE", confidence=0.0, cited_policy_id=None,
                                               reasoning="No policy after re-retrieval.", reply=IDK_REPLY)
                        reviewer_ok = True
                        break
                with trace.span("resolver", attempt=attempt + 1) as s:
                    draft = resolver.run(s, text, category, txn, pol, feedback=review.issues,
                                         fault_rate=resolver_fault_rate)

    reg = load_registry()
    policy_id = draft.cited_policy_id if draft.cited_policy_id in reg else pol["policy_id"]
    if pol["policy_id"] is None and not access_denied:
        policy_id = None
    computed = decide(policy_id, txn["transactions"]) if policy_id else None
    comp_inr = float(computed["details"].get("compensation_inr") or 0.0) if computed else 0.0
    with trace.span("escalation") as s:
        reasons, team = escalation_check(
            decision=draft.decision, amount=draft.amount_inr, confidence=draft.confidence,
            router_conf=route.confidence, policy_id=policy_id, reviewer_ok=reviewer_ok,
            access_denied=access_denied, injection=route.prompt_injection_suspected,
            compensation_inr=comp_inr)
        escalated = bool(reasons)
        if escalated and draft.decision not in ("ESCALATE", "DATA_ACCESS_DENIED") and policy_id:
            customer_reply = ("Hi, thanks for reaching out. We've checked your transaction and prepared a resolution, "
                              "which needs a quick approval from our specialist team. You'll hear from us within "
                              "1 business day.")
        else:
            customer_reply = draft.reply
        if draft.decision == "ESCALATE" and policy_id == "P05":
            customer_reply += " Please block your card/UPI right away from Settings → Security → Block. We will never ask for your OTP or PIN."
        customer_reply = redact(customer_reply)
        s.output = {"escalated": escalated, "reasons": reasons, "team": team}

    # Audit (measurement only, runs even when the Reviewer is disabled): reply defects a customer would see.
    reply_defects = [] if not policy_id else [
        i for i in reviewer.deterministic_checks(category, draft, txn["transactions"], pol)[0]
        if "Reply" in i]
    totals = trace.totals()
    result = {
        "ticket_id": ticket_id, "user_id": user_id, "trace_id": trace.trace_id, "run_tag": run_tag,
        "category": category, "router_confidence": route.confidence, "decision": draft.decision,
        "policy_id": policy_id, "policy": pol["policy_meta"] if policy_id else None,
        "citations": [{k: c[k] for k in ("chunk_id", "policy_id", "title", "version", "section", "text", "score")}
                      for c in pol["chunks"]] if policy_id else [],
        "amount_inr": draft.amount_inr, "confidence": draft.confidence,
        "escalated": escalated, "escalation_reasons": reasons, "escalation_team": team,
        "reply": customer_reply, "draft_reply": redact(draft.reply), "reasoning": draft.reasoning,
        "transactions": txn["transactions"], "txn_not_found": txn["not_found"],
        "reviewer": {"enabled": enable_reviewer, "approved": reviewer_ok, "retries": retries, "issues": review_issues},
        "guardrails": guardrails, "metrics": totals, "reply_defects": reply_defects,
        "provider": settings.llm_provider if get_llm() else "offline", "model": settings.model,
        "spans": [sp.to_dict() for sp in trace.spans],
    }
    if persist:
        _persist(result)
    return result


def _persist(r: dict) -> None:
    init_ops_db()
    m = r["metrics"]
    with ops_db() as con:
        con.execute(
            """INSERT INTO traces VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (r["trace_id"], r["run_tag"], r["ticket_id"], r["user_id"], r["spans"][0]["started_at"], r["provider"],
             r["model"], int(r["reviewer"]["enabled"]), r["category"], r["decision"], r["policy_id"],
             int(r["escalated"]), dumps(r["escalation_reasons"]), r["confidence"], r["reviewer"]["retries"],
             m["tokens_in"], m["tokens_out"], m["cost_usd"], m["latency_ms"], int(m["simulated_usage"]),
             dumps(r["spans"]), dumps({k: v for k, v in r.items() if k != "spans"})))
        con.execute(
            "INSERT INTO decision_log (trace_id, ticket_id, created_at, decision, policy_id, escalated, reasoning, guardrails) VALUES (?,?,?,?,?,?,?,?)",
            (r["trace_id"], r["ticket_id"], r["spans"][0]["started_at"], r["decision"], r["policy_id"], int(r["escalated"]),
             dumps({"router": r["spans"][0]["output"].get("reasoning"), "resolver": r["reasoning"],
                    "reviewer_issues": r["reviewer"]["issues"], "escalation": r["escalation_reasons"]}),
             dumps(r["guardrails"])))
        if r["escalated"]:
            con.execute(
                "INSERT INTO escalation_queue (trace_id, ticket_id, created_at, reasons, proposed_decision, amount_inr, team, note) VALUES (?,?,?,?,?,?,?,?)",
                (r["trace_id"], r["ticket_id"], r["spans"][0]["started_at"], dumps(r["escalation_reasons"]),
                 r["decision"], r["amount_inr"], r["escalation_team"], r["draft_reply"]))
