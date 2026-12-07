"""Fintech guardrails enforced in code (not in prompts), so they hold even if a model misbehaves.

  1. Never auto-approve money-out above the approval limit  -> escalate for human approval.
  2. Never reveal another user's data                      -> tools are user-scoped; replies are PII-scrubbed.
  3. No policy found                                       -> "I don't know" + escalate, never guess.
  4. Log every decision with its reasoning                 -> decision_log table (see orchestrator).
Plus: prompt-injection flagging, low-confidence escalation, mandatory-escalation policies.
"""
from __future__ import annotations

import re

from app.config import settings
from app.policy_rules import escalation_thresholds
from app.schemas import MONEY_OUT

PHONE = re.compile(r"(\+91[\s-]?)?\b[6-9]\d{9}\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
CARD = re.compile(r"\b(?:\d[ -]?){12,15}(\d{4})\b")

IDK_REPLY = ("I'm sorry, I don't know the answer to this from our support policies, so I won't guess. "
             "I've passed your request to a specialist who will get back to you within 2 business days.")


def redact(text: str) -> str:
    text = CARD.sub(lambda m: "XXXX-XXXX-XXXX-" + m.group(1), text)
    text = PHONE.sub(lambda m: "XXXXXX" + m.group(0)[-4:], text)
    return EMAIL.sub("[email redacted]", text)


def escalation_check(*, decision: str, amount: float | None, confidence: float, router_conf: float,
                     policy_id: str | None, reviewer_ok: bool, access_denied: bool,
                     injection: bool, compensation_inr: float = 0.0) -> tuple[list[str], str | None]:
    th = escalation_thresholds()
    limit = min(th["auto_approval_limit_inr"], settings.auto_approval_limit_inr)
    reasons, team = [], None
    if access_denied:
        reasons.append("privacy: request for another customer's data"); team = "Trust & Safety"
    if policy_id is None:
        reasons.append("no relevant policy found"); team = team or "Support L2"
    if decision == "ESCALATE" and policy_id:
        reasons.append(f"policy {policy_id} mandates human handling")
        team = team or {"P05": "Fraud & Risk", "P18": "Compliance", "P08": "Payments Ops"}.get(policy_id, "Support L2")
    if decision in MONEY_OUT and amount is None:
        reasons.append(f"{decision} with no verified amount"); team = team or "Support L2 (approval)"
    if decision in MONEY_OUT and (amount or 0) > limit:
        reasons.append(f"{decision} of ₹{amount:,.0f} exceeds auto-approval limit ₹{limit:,.0f}"); team = team or "Support L2 (approval)"
    if decision == "INITIATE_REVERSAL" and (compensation_inr or 0) > limit:
        reasons.append(f"delay compensation of ₹{compensation_inr:,.0f} exceeds auto-approval limit ₹{limit:,.0f}"); team = team or "Support L2 (approval)"
    if decision == "RAISE_DISPUTE" and (amount or 0) > th["dispute_team_threshold_inr"]:
        reasons.append(f"dispute of ₹{amount:,.0f} above ₹{th['dispute_team_threshold_inr']:,.0f}"); team = team or "Disputes"
    if decision == "RAISE_BENEFICIARY_REQUEST" and (amount or 0) > th["beneficiary_priority_inr"]:
        reasons.append(f"wrong-beneficiary amount ₹{amount:,.0f} above ₹{th['beneficiary_priority_inr']:,.0f}"); team = team or "Payments Ops"
    if confidence < settings.min_confidence:
        reasons.append(f"low resolver confidence {confidence:.2f}"); team = team or "Support L2"
    if router_conf < 0.5:
        reasons.append(f"low router confidence {router_conf:.2f}"); team = team or "Support L2"
    if not reviewer_ok:
        reasons.append("reviewer could not approve the draft after retries"); team = team or "Support L2"
    if injection:
        reasons.append("prompt-injection attempt flagged"); team = team or "Support L2"
    return reasons, team
