"""Reviewer (self-reflection): check the Resolver's draft against the facts and the policy; send it back if wrong.

Two layers:
  1. Deterministic checks (always on): citation grounding, policy/category fit, policy-as-code decision check,
     every ₹ amount in the reply is backed by the data or the policy, and reply safety (no OTP/PIN requests).
  2. LLM critique (Vertex mode): reads the draft, the facts and the policy text and flags anything else.
"""
from __future__ import annotations

import re

from app.llm import call_llm, compact, get_llm
from app.policy_rules import decide
from app.rag.registry import load_registry
from app.schemas import ResolverOutput, ReviewOutput
from app.tracing import Span

SYSTEM = """You are the Reviewer for PayNest support. Check the draft decision and reply against the
transaction facts and the policy text. Reject (approved=false) if: the decision does not follow the policy,
any amount/date/status in the reply contradicts the facts, the reply promises something the policy does not
allow, it asks for OTP/PIN/CVV, or it reveals data about anyone other than the customer. List concrete issues."""

AMOUNT = re.compile(r"₹\s?([\d,]+(?:\.\d+)?)")
UNSAFE = [r"\b(share|send|tell)\b.{0,30}\b(otp|pin|cvv|password)\b"]
INTERNAL_ONLY = {"P11", "P13", "P19"}


def _policy_amounts() -> set[float]:
    vals = set()
    for meta in load_registry().values():
        for m in AMOUNT.findall(meta["body"]):
            vals.add(float(m.replace(",", "")))
    return vals


def deterministic_checks(category: str, draft: ResolverOutput, txns: list[dict], pol: dict) -> tuple[list[str], dict]:
    issues, hints = [], {}
    pid = draft.cited_policy_id
    retrieved = {c["policy_id"] for c in pol["candidates"]}
    if draft.decision != "ESCALATE" and not pid:
        issues.append("Decision made without citing a policy.")
    if pid and pid not in retrieved:
        issues.append(f"Cited policy {pid} was not in the retrieved evidence (ungrounded citation).")
    if pid:
        meta = load_registry().get(pid, {})
        cats = set(meta.get("categories", []))
        if category == "other":
            issues.append(f"Ticket matched no supported support category, yet the draft relies on {pid} "
                          f"({meta.get('title')}). Verify the policy really answers it; otherwise say I don't know.")
            hints["refilter_category"] = "other"
        elif pid in INTERNAL_ONLY or category not in cats:
            issues.append(f"Cited policy {pid} ({meta.get('title')}) does not govern '{category}' tickets.")
            hints["refilter_category"] = category
        expected = decide(pid, txns) if pid not in INTERNAL_ONLY else None
        if expected and expected["decision"] != draft.decision and category in cats:
            issues.append(f"Policy {pid} prescribes {expected['decision']} for these facts ({expected['reasoning']}), "
                          f"draft says {draft.decision}.")
            hints["suggested_decision"] = expected["decision"]
    allowed = _policy_amounts() | {round(t["amount_inr"], 2) for t in txns}
    if draft.amount_inr is not None:
        allowed.add(round(draft.amount_inr, 2))
    exp = decide(pid, txns) if pid else None
    if exp:
        for v in (exp["amount_inr"], exp["details"].get("compensation_inr")):
            if v is not None:
                allowed.add(round(float(v), 2))
    for m in AMOUNT.findall(draft.reply):
        v = round(float(m.replace(",", "")), 2)
        if v not in allowed:
            issues.append(f"Reply mentions ₹{m}, which is not supported by the transaction data or policy.")
    if any(re.search(p, draft.reply.lower()) for p in UNSAFE):
        issues.append("Reply asks the customer for a secret (OTP/PIN/CVV/password).")
    return issues, hints


def run(span: Span, text: str, category: str, draft: ResolverOutput, txn: dict, pol: dict) -> ReviewOutput:
    issues, hints = deterministic_checks(category, draft, txn["transactions"], pol)
    span.tool_calls.append({"action": "deterministic_checks", "issues": issues, "hints": hints})
    if get_llm() is not None:
        prompt = (f"<ticket>\n{text}\n</ticket>\nFacts: {compact(txn['transactions'])}\n"
                  f"Policy chunks: {compact([{'id': c['chunk_id'], 'text': c['text']} for c in pol['chunks']])}\n"
                  f"Draft: {draft.model_dump_json()}")
        llm_review = call_llm(span, SYSTEM, prompt, ReviewOutput, lambda: ReviewOutput(approved=True))
        issues += [f"LLM reviewer: {i}" for i in llm_review.issues] if not llm_review.approved else []
    out = ReviewOutput(approved=not issues, issues=issues, suggested_decision=hints.get("suggested_decision"))
    span.output = {**out.model_dump(), "hints": hints}
    span.input = {"draft_decision": draft.decision, "cited_policy": draft.cited_policy_id}
    out.__dict__["hints"] = hints
    return out
