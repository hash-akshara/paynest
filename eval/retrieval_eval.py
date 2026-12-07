"""Retrieval-only eval: hit@1 / hit@3 of the expected policy for three query strategies."""
from __future__ import annotations

import json

from app.agents import router
from app.agents.policy import build_query, multi_query_search
from app.agents.transaction import run as txn_run
from app.config import ROOT
from app.orchestrator import merchants
from app.rag.store import get_store
from app.tracing import Span


def main() -> None:
    store = get_store()
    rows = [json.loads(l) for l in (ROOT / "data/eval/eval_tickets.jsonl").read_text().splitlines() if l.strip()]
    rows = [r for r in rows if r["expected"]["policy"] and r["expected"]["category"] != "privacy"]
    stats = {k: {"hit@1": 0, "hit@3": 0, "misses": []} for k in ("raw", "expanded", "rrf")}
    for r in rows:
        rt = router.run(Span("router"), r["text"], merchants())
        tx = txn_run(Span("txn"), r["text"], r["user_id"], rt) if rt.needs_transaction_lookup else {"transactions": []}
        q = build_query(r["text"], rt.category, tx["transactions"])
        for name, hits in (("raw", store.search(r["text"], k=8)), ("expanded", store.search(q, k=8)),
                           ("rrf", multi_query_search(store, r["text"], q, 8))):
            pols = list(dict.fromkeys(h["policy_id"] for h in hits))
            exp = r["expected"]["policy"]
            stats[name]["hit@1"] += pols[:1] == [exp]
            stats[name]["hit@3"] += exp in pols[:3]
            if pols[:1] != [exp]:
                stats[name]["misses"].append(f"{r['ticket_id']}: got {pols[:1]}, want {exp}")
    n = len(rows)
    for name, s in stats.items():
        print(f"{name:9s} hit@1={s['hit@1'] / n:.2f} hit@3={s['hit@3'] / n:.2f}  misses: {s['misses']}")


if __name__ == "__main__":
    main()
