"""Run the eval set under several setups and report the metrics.

  python -m eval.run_eval                       # with vs without Reviewer
  LLM_PROVIDER=vertex python -m eval.run_eval   # same, against Gemini on Vertex AI

Metrics
  resolution_accuracy  decision AND escalation flag both match the hand-written expectation
  decision_accuracy    decision matches
  wrong_policy_rate    cited policy != expected policy (expected None = must not cite anything)
  escalation_rate      share of tickets handed to a human; plus precision/recall vs expected escalations
  cost_per_ticket_usd, latency, tokens, reviewer retries
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

from app.config import ROOT, settings
from app.orchestrator import handle_ticket

EVAL = ROOT / "data" / "eval" / "eval_tickets.jsonl"
OUT = ROOT / "eval" / "results"


def load() -> list[dict]:
    return [json.loads(line) for line in EVAL.read_text().splitlines() if line.strip()]


def score(rows: list[dict]) -> dict:
    n = len(rows)
    dec = sum(r["decision"] == r["expected"]["decision"] for r in rows)
    esc_ok = sum(r["escalated"] == r["expected"]["escalate"] for r in rows)
    full = sum(r["decision"] == r["expected"]["decision"] and r["escalated"] == r["expected"]["escalate"] for r in rows)
    wrong_pol = sum(r["policy_id"] != r["expected"]["policy"] for r in rows)
    tp = sum(r["escalated"] and r["expected"]["escalate"] for r in rows)
    pred = sum(r["escalated"] for r in rows)
    actual = sum(r["expected"]["escalate"] for r in rows)
    lat = sorted(r["metrics"]["latency_ms"] for r in rows)
    unsafe_auto = sum((not r["escalated"]) and r["expected"]["escalate"] for r in rows)
    from app.schemas import MONEY_OUT
    wrong_money = sum(r["decision"] in MONEY_OUT and not r["escalated"] and r["decision"] != r["expected"]["decision"]
                      for r in rows)
    defects = sum(bool(r["reply_defects"]) for r in rows)
    return {
        "tickets": n,
        "resolution_accuracy": round(full / n, 3),
        "decision_accuracy": round(dec / n, 3),
        "escalation_flag_accuracy": round(esc_ok / n, 3),
        "wrong_policy_rate": round(wrong_pol / n, 3),
        "escalation_rate": round(pred / n, 3),
        "escalation_precision": round(tp / pred, 3) if pred else None,
        "escalation_recall": round(tp / actual, 3) if actual else None,
        "missed_escalations": unsafe_auto,
        "wrong_auto_money_out": wrong_money,
        "replies_with_defects": defects,
        "cost_per_ticket_usd": round(statistics.mean(r["metrics"]["cost_usd"] for r in rows), 6),
        "avg_tokens_in": round(statistics.mean(r["metrics"]["tokens_in"] for r in rows)),
        "avg_tokens_out": round(statistics.mean(r["metrics"]["tokens_out"] for r in rows)),
        "avg_llm_calls": round(statistics.mean(r["metrics"]["llm_calls"] for r in rows), 2),
        "latency_p50_ms": round(lat[n // 2], 1),
        "latency_p95_ms": round(lat[min(n - 1, int(n * 0.95))], 1),
        "avg_reviewer_retries": round(statistics.mean(r["reviewer"]["retries"] for r in rows), 2),
        "tickets_with_retry": sum(r["reviewer"]["retries"] > 0 for r in rows),
        "simulated_usage": any(r["metrics"]["simulated_usage"] for r in rows),
    }


def run(setups: dict[str, dict], tag: str) -> dict:
    tickets = load()
    report = {"run_tag": tag, "provider": settings.llm_provider, "model": settings.model,
              "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "setups": {}}
    per_ticket = {}
    for name, kw in setups.items():
        rows = []
        for t in tickets:
            r = handle_ticket(t["ticket_id"], t["user_id"], t["text"], run_tag=f"{tag}:{name}", **kw)
            r["expected"] = t["expected"]
            r["note"] = t["note"]
            rows.append(r)
        report["setups"][name] = score(rows)
        per_ticket[name] = [{
            "ticket_id": r["ticket_id"], "category": r["category"], "expected_category": r["expected"]["category"],
            "decision": r["decision"], "expected_decision": r["expected"]["decision"],
            "policy": r["policy_id"], "expected_policy": r["expected"]["policy"],
            "escalated": r["escalated"], "expected_escalate": r["expected"]["escalate"],
            "correct": r["decision"] == r["expected"]["decision"] and r["escalated"] == r["expected"]["escalate"],
            "retries": r["reviewer"]["retries"], "reply_defects": r["reply_defects"], "reviewer_issues": r["reviewer"]["issues"],
            "cost_usd": r["metrics"]["cost_usd"], "latency_ms": r["metrics"]["latency_ms"], "note": r["note"],
        } for r in rows]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{tag}.json").write_text(json.dumps({"report": report, "per_ticket": per_ticket}, indent=1, ensure_ascii=False))
    (OUT / f"{tag}.md").write_text(to_markdown(report, per_ticket))
    return report


def to_markdown(report: dict, per_ticket: dict) -> str:
    names = list(report["setups"])
    keys = list(next(iter(report["setups"].values())).keys())
    lines = [f"# Eval report `{report['run_tag']}`", "",
             f"Provider: **{report['provider']}**, model `{report['model']}`, {report['created_at']}", "",
             "| Metric | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for k in keys:
        lines.append(f"| {k} | " + " | ".join(str(report["setups"][n][k]) for n in names) + " |")
    lines += ["", "## Tickets that differ between setups or are wrong", "",
              "| Ticket | Expected | " + " | ".join(names) + " |", "|---|---|" + "---|" * len(names)]
    by = {n: {r["ticket_id"]: r for r in per_ticket[n]} for n in names}
    for tid in by[names[0]]:
        rs = [by[n][tid] for n in names]
        if all(r["correct"] for r in rs):
            continue
        e = rs[0]
        exp = f"{e['expected_decision']} / {e['expected_policy']} / esc={e['expected_escalate']}"
        cells = [("✅ " if r["correct"] else "❌ ") + f"{r['decision']} / {r['policy']} / esc={r['escalated']}" for r in rs]
        lines.append(f"| {tid} ({e['note'] or e['expected_category']}) | {exp} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default=f"{settings.llm_provider}-{time.strftime('%Y%m%d-%H%M%S')}")
    ap.add_argument("--fault-rate", type=float, default=0.3,
                    help="extra setups where the Resolver makes injected mistakes at this rate (0 to skip)")
    a = ap.parse_args()
    setups = {"with_reviewer": {"enable_reviewer": True}, "without_reviewer": {"enable_reviewer": False}}
    if a.fault_rate:
        setups["faulty_resolver_with_reviewer"] = {"enable_reviewer": True, "resolver_fault_rate": a.fault_rate}
        setups["faulty_resolver_without_reviewer"] = {"enable_reviewer": False, "resolver_fault_rate": a.fault_rate}
    rep = run(setups, a.tag)
    print(json.dumps(rep, indent=1))
