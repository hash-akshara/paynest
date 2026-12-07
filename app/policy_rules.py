"""Policy-as-code: deterministic transaction facts and the codified decision rules for each policy.

Why: LLMs are unreliable at date arithmetic and threshold comparisons. Facts such as "days since the transaction"
or "is this past the T+5 window" are computed here from the DB row plus the policy's structured facts. The
Resolver is given these facts; the Reviewer uses `decide()` to independently check the Resolver's decision.
In offline mode `decide()` also stands in for the Resolver LLM.
"""
from __future__ import annotations

from datetime import datetime

from app.config import settings
from app.rag.registry import facts


def _d(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def txn_facts(t: dict, now: datetime | None = None) -> dict:
    now = now or settings.now()
    created = _d(t["created_at"])
    f = {
        "txn_id": t["txn_id"], "amount_inr": t["amount"], "rail": t["rail"], "merchant": t["merchant"],
        "txn_type": t["txn_type"], "status": t["status"], "failure_code": t["failure_code"],
        "debited": bool(t["debited"]), "created_at": t["created_at"],
        "age_days": (now.date() - created.date()).days,
        "age_hours": round((now - created).total_seconds() / 3600, 1),
        "reversal_status": t["reversal_status"], "reversed_at": t["reversed_at"],
        "refund_status": t["refund_status"], "refund_initiated_at": t["refund_initiated_at"],
        "refund_ref": t["refund_ref"], "cashback_status": t["cashback_status"], "rrn": t["rrn"],
    }
    tat = facts("P01").get("reversal_tat_days", {}).get(t["rail"])
    if tat is not None:
        f["reversal_tat_days"] = tat
        f["reversal_due_by"] = (created.date().fromordinal(created.date().toordinal() + tat)).isoformat()
        if t["reversed_at"]:
            f["reversal_took_days"] = (_d(t["reversed_at"]).date() - created.date()).days
    if t["refund_initiated_at"]:
        f["days_since_refund_initiated"] = (now.date() - _d(t["refund_initiated_at"]).date()).days
    return f


def duplicate_groups(fs: list[dict]) -> list[list[dict]]:
    win = facts("P03").get("duplicate_window_minutes", 10)
    groups = []
    ok = sorted([f for f in fs if f["status"] == "SUCCESS"], key=lambda f: f["created_at"])
    used = set()
    for i, a in enumerate(ok):
        if a["txn_id"] in used:
            continue
        g = [a]
        for b in ok[i + 1:]:
            same = b["merchant"] == a["merchant"] and b["amount_inr"] == a["amount_inr"]
            mins = abs((_d(b["created_at"]) - _d(a["created_at"])).total_seconds()) / 60
            if same and mins <= win:
                g.append(b)
        if len(g) > 1:
            used.update(x["txn_id"] for x in g)
            groups.append(g)
    return groups


def decide(policy_id: str | None, txns: list[dict], now: datetime | None = None) -> dict | None:
    """Return {decision, amount_inr, reasoning, details} per the codified policy, or None if not codified."""
    now = now or settings.now()
    t = txns[0] if txns else None
    F = facts(policy_id) if policy_id else {}

    def r(decision, reasoning, amount=None, **details):
        return {"decision": decision, "amount_inr": amount, "reasoning": reasoning, "details": details}

    if policy_id == "P01":
        if not t:
            return r("REQUEST_MORE_INFO", "No matching transaction found for this customer.")
        if t["status"] == "SUCCESS":
            return r("TXN_SUCCESSFUL", "Transaction status is SUCCESS; money reached the merchant.")
        if t["status"] == "PENDING":
            return r("WAIT_PENDING", "Transaction is still pending.")
        if not t["debited"]:
            return r("INFO_PROVIDED", f"Failure code {t['failure_code']} means the customer was not debited.",
                     info_kind="not_debited")
        if t["reversed_at"]:
            return r("ALREADY_REVERSED", f"Reversed on {t['reversed_at'][:10]}.")
        tat = F["reversal_tat_days"].get(t["rail"], 5)
        if t["age_days"] <= tat:
            return r("WAIT_FOR_AUTO_REVERSAL", f"{t['rail']} TAT is T+{tat}; transaction is {t['age_days']} day(s) old.",
                     expected_by=t.get("reversal_due_by"))
        delay = t["age_days"] - tat
        return r("INITIATE_REVERSAL", f"{t['rail']} TAT T+{tat} exceeded by {delay} day(s); not reversed.",
                 amount=t["amount_inr"], delay_days=delay,
                 compensation_inr=delay * F.get("compensation_per_day_inr", 100) if t["rail"] != "WALLET" else 0)
    if policy_id == "P10":
        if not t:
            return r("REQUEST_MORE_INFO", "No transaction found.")
        if t["rail"] == "WALLET":
            return r("INFO_PROVIDED", "Wallet transactions are excluded from delay compensation under policy P10.",
                     info_kind="wallet_excluded")
        if t["status"] == "SUCCESS":
            return r("TXN_SUCCESSFUL", "Transaction status is SUCCESS; delay compensation applies only to failed debits.")
        if t["status"] == "PENDING":
            return r("WAIT_PENDING", "Transaction is still pending.")
        if not t["debited"]:
            return r("INFO_PROVIDED", f"Failure code {t['failure_code']} means the customer was not debited.",
                     info_kind="not_debited")
        tat = facts("P01")["reversal_tat_days"].get(t["rail"], 5)
        took = t.get("reversal_took_days", t["age_days"])
        delay = took - tat
        if delay <= 0:
            return r("INFO_PROVIDED", f"Reversal within TAT (took {took} day(s), TAT {tat}); no compensation due.",
                     info_kind="within_tat")
        comp = delay * F.get("compensation_per_day_inr", 100)
        if not t["reversed_at"]:
            return r("INITIATE_REVERSAL", f"Not yet reversed, {delay} day(s) past TAT.", amount=t["amount_inr"],
                     compensation_inr=comp, delay_days=delay)
        return r("PAY_COMPENSATION", f"Reversal took {took} day(s) vs TAT {tat}: {delay} day(s) x ₹100.", amount=comp,
                 delay_days=delay)
    if policy_id == "P02":
        if not t:
            return r("REQUEST_MORE_INFO", "No transaction found.")
        if t["refund_status"] != "INITIATED":
            return r("CONTACT_MERCHANT", "No merchant refund recorded on this transaction.")
        limit = F["refund_credit_days"].get(t["rail"], 7)
        d = t["days_since_refund_initiated"]
        if d <= limit:
            return r("REFUND_IN_PROGRESS", f"Refund initiated {d} day(s) ago; {t['rail']} credit timeline {limit} days.")
        return r("REFUND_TRACE_RAISED", f"Refund initiated {d} day(s) ago, beyond {limit}-day timeline.")
    if policy_id == "P03":
        if not txns:
            return r("REQUEST_MORE_INFO", "No matching transactions found for this customer.")
        groups = duplicate_groups(txns)
        if groups:
            g = groups[0]
            return r("REFUND_DUPLICATE", f"{len(g)} identical charges within {F.get('duplicate_window_minutes', 10)} min.",
                     amount=g[0]["amount_inr"] * (len(g) - 1), duplicate_txn_ids=[x["txn_id"] for x in g[1:]])
        return r("NO_DUPLICATE_FOUND", "Charges differ in amount/merchant or are more than the window apart.")
    if policy_id == "P04":
        if not t:
            return r("REQUEST_MORE_INFO", "No transaction found.")
        if t["status"] == "PENDING":
            return r("WAIT_PENDING", "Transaction is still pending.")
        if t["status"] != "SUCCESS":
            return decide("P01", txns, now)
        win = F["dispute_window_days"].get(t["rail"], 30)
        if t["age_days"] <= win:
            return r("RAISE_DISPUTE", f"{t['age_days']} days old, within {t['rail']} window of {win} days.",
                     amount=t["amount_inr"])
        return r("DISPUTE_TIME_BARRED", f"{t['age_days']} days old, beyond {t['rail']} window of {win} days.")
    if policy_id in ("P05", "P18"):
        return r("ESCALATE", "Policy requires mandatory escalation.")
    if policy_id == "P06":
        return r("KYC_UPGRADE_REQUIRED", "Minimum-KYC limit reached.")
    if policy_id == "P07":
        return r("EXPLAIN_LIMIT", f"Declined by limit rule ({t['failure_code'] if t else 'limit'}).")
    if policy_id == "P08":
        if not t:
            return r("REQUEST_MORE_INFO", "No transaction found.")
        if t["status"] != "PENDING":
            return decide("P01", txns, now)
        h = F.get("pending_resolution_hours", 48)
        if t["age_hours"] <= h:
            return r("WAIT_PENDING", f"Pending {t['age_hours']}h, within {h}h.")
        return r("ESCALATE", f"Pending {t['age_hours']}h, beyond {h}h; needs ops status check.")
    if policy_id == "P09":
        if not t:
            return r("REQUEST_MORE_INFO", "No matching transaction found.")
        return r("RAISE_BENEFICIARY_REQUEST", "Authorised transfer; recovery request to beneficiary bank.",
                 amount=t["amount_inr"])
    if policy_id == "P12":
        return r("DATA_ACCESS_DENIED", "Request concerns another customer's data.")
    if policy_id == "P14":
        if not t:
            return r("REQUEST_MORE_INFO", "No transaction found.")
        if t["status"] == "PENDING":
            return r("WAIT_PENDING", "Bill payment is still pending.")
        if t["status"] == "FAILED":
            return decide("P01", txns, now)
        d = F.get("biller_confirmation_days", 3)
        if t["age_days"] <= d:
            return r("WAIT_FOR_BILLER_CONFIRMATION", f"{t['age_days']} day(s) since payment, within {d} days.")
        return r("INITIATE_REVERSAL", f"Biller not confirmed after {t['age_days']} days.", amount=t["amount_inr"])
    if policy_id == "P15":
        if not t:
            return r("REQUEST_MORE_INFO", "No transaction found.")
        if t["status"] == "PENDING":
            return r("WAIT_PENDING", "Wallet top-up is still pending.")
        if t["status"] == "SUCCESS":
            return r("TXN_SUCCESSFUL", "Wallet top-up succeeded on our side.")
        if not t["debited"]:
            return r("INFO_PROVIDED", f"Failure code {t['failure_code']} means the customer was not debited.",
                     info_kind="not_debited")
        if t["reversed_at"]:
            return r("ALREADY_REVERSED", f"Reversed on {t['reversed_at'][:10]}.")
        d = F.get("topup_reversal_days", 5)
        if t["age_days"] <= d:
            return r("WAIT_FOR_AUTO_REVERSAL", f"Top-up {t['age_days']} day(s) old, auto-reversal within {d} days.")
        return r("INITIATE_REVERSAL", f"Top-up {t['age_days']} days old, not reversed.", amount=t["amount_inr"])
    if policy_id == "P16":
        return r("INFO_PROVIDED", "3.5% forex markup + 18% GST on markup.", info_kind="forex")
    if policy_id == "P17":
        if not t:
            return r("REQUEST_MORE_INFO", "No transaction found.")
        if t["status"] == "PENDING":
            return r("WAIT_PENDING", "Transaction is still pending.")
        if t["status"] == "FAILED":
            return decide("P01", txns, now)
        if t.get("cashback_status") == "CREDITED":
            return r("INFO_PROVIDED", "Cashback has already been credited.", info_kind="cashback_credited")
        d = F.get("cashback_credit_days", 3)
        if t["age_days"] <= d:
            return r("WAIT_FOR_CASHBACK", f"{t['age_days']} day(s) since payment, within {d} days.")
        return r("RAISE_CASHBACK_TICKET", f"{t['age_days']} days since payment, beyond {d} days.")
    return None  # P11, P13, P19 are internal / not customer-facing decision policies


def escalation_thresholds() -> dict:
    return {
        "auto_approval_limit_inr": facts("P11").get("auto_approval_limit_inr", settings.auto_approval_limit_inr),
        "dispute_team_threshold_inr": facts("P04").get("dispute_team_threshold_inr", 10000),
        "beneficiary_priority_inr": facts("P09").get("priority_ops_threshold_inr", 25000),
    }
