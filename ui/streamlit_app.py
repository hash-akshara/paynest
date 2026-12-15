"""Streamlit UI: support-agent console, ops dashboard, trace explorer, eval results.

If API_URL is set the UI calls the FastAPI backend (Cloud Run); otherwise it runs the pipeline in-process.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

API_URL = os.environ.get("API_URL", "").strip().rstrip("/")
API_KEY = os.environ.get("API_KEY", "").strip()
BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET = "#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6"
AGENT_COLORS = {"router": BLUE, "transaction": ORANGE, "policy": AQUA, "resolver": YELLOW, "reviewer": MAGENTA,
                "guardrail": VIOLET, "escalation": GREEN}

st.set_page_config(page_title="PayNest Support Agents", page_icon="💳", layout="wide")


def _id_token() -> str | None:
    """On Cloud Run, fetch an identity token so the UI can call the private API service."""
    if not os.environ.get("K_SERVICE"):
        return None
    req = urllib.request.Request(
        "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity?audience="
        + urllib.parse.quote(API_URL, safe=""),
        headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.read().decode()


def api(path: str, body: dict | None = None):
    headers = {"Content-Type": "application/json", "X-API-Key": API_KEY}
    tok = _id_token()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    req = urllib.request.Request(API_URL + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers=headers,
                                 method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def get_tickets() -> list[dict]:
    if API_URL:
        return api("/tickets")
    from app.db import core_db
    with core_db() as con:
        return [dict(r) for r in con.execute("SELECT * FROM tickets ORDER BY ticket_id")]


def resolve(ticket_id: str, user_id: str, text: str, reviewer: bool) -> dict:
    if API_URL:
        return api("/tickets/resolve", {"ticket_id": ticket_id, "user_id": user_id, "text": text, "enable_reviewer": reviewer})
    from app.orchestrator import handle_ticket
    return handle_ticket(ticket_id, user_id, text, enable_reviewer=reviewer)


def get_traces(tag: str | None) -> pd.DataFrame:
    if API_URL:
        rows = api("/traces" + (f"?run_tag={urllib.parse.quote(tag, safe='')}" if tag else ""))
        for r in rows:
            r["spans"] = None
        return pd.DataFrame(rows)
    from app.metrics import load_traces
    return pd.DataFrame(load_traces(tag))


def get_trace(trace_id: str) -> dict:
    if API_URL:
        return api(f"/traces/{trace_id}")
    from app.db import ops_db
    with ops_db() as con:
        r = con.execute("SELECT * FROM traces WHERE trace_id = ?", (trace_id,)).fetchone()
    return {**json.loads(r["result_json"]), "spans": json.loads(r["spans_json"])}


def get_summary(tag: str | None) -> dict:
    if API_URL:
        return api("/metrics/summary" + (f"?run_tag={urllib.parse.quote(tag, safe='')}" if tag else ""))
    from app.metrics import summary
    return summary(tag)


def get_tags() -> list[str]:
    if API_URL:
        return sorted({t["run_tag"] for t in api("/traces?limit=5000")})
    from app.metrics import run_tags
    return run_tags()


def show_spans(spans: list[dict], key: str) -> None:
    df = pd.DataFrame([{"step": i + 1, "agent": s["agent"], "attempt": s["attempt"], "latency_ms": s["latency_ms"],
                        "tokens_in": s["tokens_in"], "tokens_out": s["tokens_out"], "tokens/sec": s.get("tokens_per_sec", 0),
                        "cost_usd": round(s["cost_usd"], 6), "llm_calls": s["llm_calls"]} for i, s in enumerate(spans)])
    df["label"] = df["step"].astype(str) + ". " + df["agent"] + df["attempt"].map(lambda a: f" (try {a})" if a > 1 else "")
    fig = px.bar(df, x="latency_ms", y="label", orientation="h", color="agent", color_discrete_map=AGENT_COLORS,
                 hover_data=["tokens_in", "tokens_out", "cost_usd"], height=60 + 34 * len(df))
    fig.update_layout(yaxis={"autorange": "reversed", "title": None}, xaxis_title="latency (ms)", bargap=0.35,
                      legend_title=None, margin=dict(l=0, r=0, t=10, b=0))
    st.plotly_chart(fig, use_container_width=True, key=f"spans-{key}")
    st.dataframe(df.drop(columns=["label"]), hide_index=True, use_container_width=True)
    for i, s in enumerate(spans):
        with st.expander(f"{i + 1}. {s['agent']}" + (f" (attempt {s['attempt']})" if s["attempt"] > 1 else "")):
            if s.get("tool_calls"):
                st.markdown("**Tool calls / reasoning steps**")
                st.json(s["tool_calls"], expanded=False)
            st.markdown("**Input**")
            st.json(s["input"], expanded=False)
            st.markdown("**Output**")
            st.json(s["output"], expanded=False)


st.title("PayNest support agents")
tab_agent, tab_ops, tab_trace, tab_eval = st.tabs(["Resolve a ticket", "Ops dashboard", "Trace explorer", "Evaluation"])

# ---------------------------------------------------------------- support agent console
with tab_agent:
    tickets = get_tickets()
    left, right = st.columns([2, 3])
    with left:
        mode = st.radio("Ticket", ["Pick from queue", "Paste a new ticket"], horizontal=True)
        if mode == "Pick from queue":
            if not tickets:
                st.info("No open tickets in the database.")
                ticket_id, user_id, text = "ADHOC", "U001", ""
            else:
                opts = {f"{t['ticket_id']} · {t['user_id']} · {t['body'][:70]}": t for t in tickets}
                t = opts[st.selectbox("Open tickets", list(opts))]
                ticket_id, user_id = t["ticket_id"], t["user_id"]
                text = st.text_area("Customer message", t["body"], height=140, disabled=True)
        else:
            ticket_id = "ADHOC"
            user_id = st.selectbox("Authenticated customer", sorted({t["user_id"] for t in tickets} | {f"U{i:03d}" for i in range(1, 41)}))
            text = st.text_area("Customer message", "Money deducted but payment failed. Txn TXN000701", height=140)
        reviewer = st.toggle("Reviewer agent (self-reflection)", value=True)
        go = st.button("Resolve", type="primary", use_container_width=True)
    with right:
        if go:
            with st.spinner("Router → Transaction → Policy → Resolver → Reviewer → Escalation"):
                st.session_state["result"] = resolve(ticket_id, user_id, text, reviewer)
        r = st.session_state.get("result")
        if r:
            st.markdown(f"### {r['decision'].replace('_', ' ').title()}")
            pol_txt = (f"{r['policy']['policy_id']} {r['policy']['title']} v{r['policy']['version']}" if r["policy"] else "no policy found")
            st.caption(f"Category **{r['category']}** · Policy **{pol_txt}** · Confidence **{r['confidence']:.0%}** · "
                       f"Cost **${r['metrics']['cost_usd']:.4f}** · Latency **{r['metrics']['latency_ms']:.0f} ms** · "
                       f"{r['metrics']['tokens_in']}→{r['metrics']['tokens_out']} tokens"
                       + (" (estimated, offline mode)" if r["metrics"]["simulated_usage"] else ""))
            if r["escalated"]:
                st.warning(f"**Escalated to {r['escalation_team']}**: " + "; ".join(r["escalation_reasons"]), icon="🧑‍💼")
            else:
                st.success("Auto-resolved: within policy and approval limits", icon="✅")
            if r["guardrails"]:
                st.caption("Guardrails triggered: " + ", ".join(r["guardrails"]))
            st.subheader("Reply to customer")
            st.text_area("Edit before sending", r["reply"], height=120, key=f"reply-{r['trace_id']}")
            if r["escalated"] and r["draft_reply"] != r["reply"]:
                with st.expander("Proposed resolution for the approver"):
                    st.write(r["draft_reply"])
            st.subheader("Why")
            st.write(r["reasoning"])
            if r["citations"]:
                st.markdown("**Policy citations**")
                for c in r["citations"]:
                    with st.expander(f"[{c['chunk_id']}] {c['policy_id']} {c['title']} v{c['version']} › {c['section']} (score {c['score']})"):
                        st.markdown(c["text"])
            if r["transactions"]:
                st.markdown("**Transaction facts** (computed from the DB, not by the LLM)")
                st.dataframe(pd.DataFrame(r["transactions"]), hide_index=True, use_container_width=True)
            rv = r["reviewer"]
            if rv["enabled"]:
                st.caption(f"Reviewer: {'approved' if rv['approved'] else 'not approved'} after {rv['retries']} retr{'y' if rv['retries'] == 1 else 'ies'}")
                for i in rv["issues"]:
                    st.caption(f"• sent back: {i}")
            st.subheader("Trace")
            show_spans(r["spans"], key="console")

# ---------------------------------------------------------------- ops dashboard
with tab_ops:
    tags = get_tags()
    if not tags:
        st.info("No traces yet. Resolve a ticket or run the eval.")
    else:
        tag = st.selectbox("Run", ["(all)"] + tags, key="ops_tag")
        tag = None if tag == "(all)" else tag
        s = get_summary(tag)
        if s.get("simulated_usage"):
            st.caption("Token counts in this run are estimated (offline mode). Run with LLM_PROVIDER=vertex for real usage.")
        k = st.columns(6)
        k[0].metric("Tickets", s["tickets"])
        k[1].metric("Auto-resolved", f"{s['auto_resolved']} ({1 - s['escalation_rate']:.0%})")
        k[2].metric("Escalated", f"{s['escalated']} ({s['escalation_rate']:.0%})")
        k[3].metric("Cost / ticket", f"${s['cost_per_ticket_usd']:.4f}")
        k[4].metric("Latency p50 / p95", f"{s['latency_p50_ms']:.0f} / {s['latency_p95_ms']:.0f} ms")
        k[5].metric("Tokens / sec", "n/a offline" if s.get("simulated_usage") else s["tokens_per_sec"])
        df = get_traces(tag)
        if not df.empty:
            df["outcome"] = df["escalated"].map({1: "Escalated", 0: "Auto-resolved", True: "Escalated", False: "Auto-resolved"})
            a, b = st.columns(2)
            with a:
                g = df.groupby(["category", "outcome"]).size().reset_index(name="tickets")
                fig = px.bar(g, y="category", x="tickets", color="outcome", orientation="h", title="Tickets by category",
                             color_discrete_map={"Auto-resolved": BLUE, "Escalated": ORANGE})
                fig.update_layout(yaxis_title=None, legend_title=None, bargap=0.3, margin=dict(l=0, r=0, t=40, b=0))
                st.plotly_chart(fig, use_container_width=True)
            with b:
                al = pd.DataFrame([{"agent": k2, "avg_ms": v} for k2, v in s["avg_latency_by_agent_ms"].items()])
                fig = px.bar(al, y="agent", x="avg_ms", orientation="h", title="Average latency per agent (ms)",
                             color_discrete_sequence=[BLUE])
                fig.update_layout(yaxis_title=None, xaxis_title=None, bargap=0.3, margin=dict(l=0, r=0, t=40, b=0))
                st.plotly_chart(fig, use_container_width=True)
            c, d = st.columns(2)
            with c:
                fig = px.histogram(df, x="cost_usd", nbins=20, title="Cost per ticket (USD)", color_discrete_sequence=[BLUE])
                fig.update_layout(bargap=0.1, yaxis_title="tickets", margin=dict(l=0, r=0, t=40, b=0))
                st.plotly_chart(fig, use_container_width=True)
            with d:
                dd = df.groupby("decision").size().reset_index(name="tickets").sort_values("tickets")
                fig = px.bar(dd, y="decision", x="tickets", orientation="h", title="Decisions", color_discrete_sequence=[BLUE])
                fig.update_layout(yaxis_title=None, bargap=0.3, margin=dict(l=0, r=0, t=40, b=0))
                st.plotly_chart(fig, use_container_width=True)
            st.subheader("Escalation queue")
            st.dataframe(df[df["escalated"].astype(bool)][["ticket_id", "category", "decision", "policy_id", "escalation_reasons", "trace_id"]],
                         hide_index=True, use_container_width=True)

# ---------------------------------------------------------------- trace explorer
with tab_trace:
    tags = get_tags()
    if tags:
        tag = st.selectbox("Run", tags, key="trace_tag")
        df = get_traces(tag)
        if not df.empty:
            cols = ["trace_id", "ticket_id", "category", "decision", "policy_id", "escalated", "reviewer_retries",
                    "tokens_in", "tokens_out", "cost_usd", "latency_ms"]
            st.dataframe(df[cols], hide_index=True, use_container_width=True)
            tid = st.selectbox("Open trace", df["trace_id"] + " · " + df["ticket_id"] + " · " + df["decision"])
            tr = get_trace(tid.split(" · ")[0])
            st.markdown(f"**{tr['ticket_id']}** · user {tr['user_id']} · {tr['category']} → **{tr['decision']}** "
                        f"({tr['policy_id'] or 'no policy'}) · escalated: {tr['escalated']}")
            show_spans(tr["spans"], key="explorer")

# ---------------------------------------------------------------- eval
with tab_eval:
    res_dir = Path(__file__).resolve().parent.parent / "eval" / "results"
    files = sorted(res_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if API_URL and not files:
        try:
            data = api("/eval/latest")
        except Exception:
            data = None
    else:
        pick = st.selectbox("Eval run", [f.stem for f in files]) if files else None
        data = json.loads((res_dir / f"{pick}.json").read_text()) if pick else None
    if not data:
        st.info("Run `python -m eval.run_eval` to produce a report.")
    else:
        rep = data["report"]
        st.caption(f"Provider {rep['provider']} · model {rep['model']} · {rep['created_at']}")
        m = pd.DataFrame(rep["setups"])
        st.dataframe(m, use_container_width=True)
        keyset = ["resolution_accuracy", "wrong_policy_rate", "escalation_rate"]
        long = m.loc[keyset].reset_index().melt(id_vars="index", var_name="setup", value_name="value")
        fig = px.bar(long, x="index", y="value", color="setup", barmode="group", title="Headline metrics by setup",
                     color_discrete_sequence=[BLUE, ORANGE, AQUA, YELLOW])
        fig.update_layout(xaxis_title=None, yaxis_tickformat=".0%", legend_title=None, bargap=0.25, bargroupgap=0.08,
                          margin=dict(l=0, r=0, t=40, b=0))
        st.plotly_chart(fig, use_container_width=True)
        setup = st.selectbox("Per-ticket results", list(data["per_ticket"]))
        st.dataframe(pd.DataFrame(data["per_ticket"][setup]), hide_index=True, use_container_width=True)
