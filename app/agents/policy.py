"""Policy agent: retrieve policy chunks (RAG) and select the one that governs this ticket, with citations."""
from __future__ import annotations

from app.llm import call_llm, compact
from app.rag.registry import facts, load_registry, policy
from app.rag.store import get_store
from app.schemas import PolicySelection
from app.tracing import Span

SYSTEM = """You are the Policy agent for PayNest support. You are given a ticket and policy chunks retrieved
from the policy knowledge base. Pick the ONE policy that governs how this ticket must be resolved and cite the
chunk ids that support it. Customer-facing decision policies are preferred over internal ones (P11 authority
matrix, P13 merchant settlement, P19 communication standards). If none of the retrieved chunks actually answers
the ticket, return relevant_policy_id = null. Do not guess."""

CATEGORY_HINTS = {
    "failed_debit": "failed transaction money debited auto-reversal",
    "refund_status": "merchant refund initiated credit timeline",
    "duplicate_charge": "duplicate charge charged twice same amount",
    "dispute": "dispute chargeback goods not delivered window",
    "fraud": "unauthorised transaction fraud did not make",
    "kyc_limit": "KYC tier wallet limit minimum KYC",
    "txn_limit": "UPI limit declined cooling period",
    "pending": "pending transaction status",
    "wrong_beneficiary": "wrong beneficiary transfer recovery",
    "bill_payment": "bill payment BBPS biller confirmation",
    "wallet_topup": "wallet top-up failure reversal",
    "cashback": "cashback rewards credit",
    "account_blocked": "account freeze blocked compliance",
    "international_fees": "international forex markup GST",
    "privacy": "another customer's data privacy",
}


def build_query(text: str, category: str, txns: list[dict]) -> str:
    q = [text, CATEGORY_HINTS.get(category, "")]
    for t in txns[:2]:
        q.append(f"{t['txn_type']} {t['rail']} status {t['status']} failure code {t['failure_code'] or ''}")
        if t["reversed_at"]:
            q.append("reversed late delay")
    return " ".join(q)


def multi_query_search(store, text: str, expanded: str, k: int, categories=None) -> list[dict]:
    """Two queries (raw ticket, ticket + category/transaction context) fused with Reciprocal Rank Fusion.
    The raw query keeps the customer's specific ask (e.g. "compensation") from being drowned out by the
    generic context terms; the expanded one helps short or vague tickets."""
    runs = [store.search(text, k=k * 2, categories=categories), store.search(expanded, k=k * 2, categories=categories)]
    fused: dict[str, dict] = {}
    for hits in runs:
        for rank, h in enumerate(hits):
            e = fused.setdefault(h["chunk_id"], {**h, "rrf": 0.0, "score": 0.0})
            e["rrf"] += 1 / (60 + rank)
            e["score"] = max(e["score"], h["score"])
    return sorted(fused.values(), key=lambda h: -h["rrf"])[:k]


def _offline_select(hits: list[dict], min_score: float, query: str) -> PolicySelection:
    best = max((h["score"] for h in hits), default=0.0)
    if best < min_score:
        return PolicySelection(search_query=query, relevant_policy_id=None,
                               reasoning=f"Best retrieval score {best} below threshold {min_score}.")
    top = hits[0]["policy_id"]
    cited, sections = [], set()
    for h in hits:  # cite up to 3 chunks of the chosen policy, from distinct sections
        if h["policy_id"] == top and h["section"] not in sections:
            cited.append(h["chunk_id"]); sections.add(h["section"])
    cited = cited[:3]
    return PolicySelection(search_query=query, relevant_policy_id=top, cited_chunk_ids=cited,
                           reasoning=f"Top retrieved policy {top} (score {hits[0]['score']}).")


def run(span: Span, text: str, category: str, txns: list[dict], restrict_categories: list[str] | None = None) -> dict:
    store = get_store()
    query = build_query(text, category, txns)
    # Single expanded query. Ablation on the eval set (hit@1 of the expected policy, 45 tickets):
    # raw ticket text 71%, raw+expanded fused with RRF 87%, expanded only 96%. See eval/retrieval_eval.py.
    hits = store.search(query, k=8, categories=restrict_categories)
    span.tool_calls.append({"action": "vector_search", "query": query[:300], "filter": restrict_categories,
                            "hits": [(h["chunk_id"], h["score"]) for h in hits]})
    prompt = (f"<ticket>\n{text}\n</ticket>\nRouter category: {category}\n"
              f"Retrieved chunks:\n" + "\n".join(
                  f"[{h['chunk_id']}] ({h['policy_id']} {h['title']} v{h['version']} > {h['section']}, score {h['score']})\n{h['text']}"
                  for h in hits))
    sel = call_llm(span, SYSTEM, prompt, PolicySelection, lambda: _offline_select(hits, store.min_score, query))
    pid = sel.relevant_policy_id
    if pid and pid not in load_registry():
        pid = None
    top_score = max((h["score"] for h in hits), default=0.0)
    pid_score = max((h["score"] for h in hits if h["policy_id"] == pid), default=0.0) if pid else 0.0
    if pid and pid_score < store.min_score * 0.5:
        pid = None  # guardrail: never accept a policy the retriever barely matched
    by_id = {h["chunk_id"]: h for h in hits}
    chunks = ([by_id[c] for c in sel.cited_chunk_ids if c in by_id and by_id[c]["policy_id"] == pid]
              or [h for h in hits if h["policy_id"] == pid][:3]) if pid else []
    result = {
        "policy_id": pid, "chunks": chunks if pid else [], "candidates": hits,
        "policy_meta": ({k: policy(pid)[k] for k in ("policy_id", "title", "version", "effective_date", "categories")}
                        if pid else None),
        "facts": facts(pid) if pid else {}, "reasoning": sel.reasoning,
        "top_score": top_score,
    }
    span.output = {"policy_id": pid, "cited": [c["chunk_id"] for c in result["chunks"]],
                   "top_score": result["top_score"], "reasoning": sel.reasoning}
    return result
