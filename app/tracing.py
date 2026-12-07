"""Per-request tracing: one Trace per ticket, one Span per agent step (including Reviewer retries).

Each span records latency, tokens in/out, tokens/sec, cost and a summary of inputs/outputs, so a single
ticket can be opened in the dashboard and replayed step by step.
"""
from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from app.config import settings


def cost_usd(tokens_in: int, tokens_out: int) -> float:
    return tokens_in / 1e6 * settings.price_in_per_m + tokens_out / 1e6 * settings.price_out_per_m


@dataclass
class Span:
    agent: str
    attempt: int = 1
    started_at: str = ""
    latency_ms: float = 0.0
    llm_latency_ms: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    llm_calls: int = 0
    cost_usd: float = 0.0
    simulated_usage: bool = False
    model: str = ""
    input: dict = field(default_factory=dict)
    output: dict = field(default_factory=dict)
    tool_calls: list = field(default_factory=list)
    error: str | None = None

    @property
    def tokens_per_sec(self) -> float:
        return self.tokens_out / (self.llm_latency_ms / 1000) if self.llm_latency_ms > 0 else 0.0

    def add_usage(self, tokens_in: int, tokens_out: int, latency_ms: float, model: str, simulated: bool) -> None:
        self.tokens_in += tokens_in
        self.tokens_out += tokens_out
        self.llm_latency_ms += latency_ms
        self.llm_calls += 1
        self.cost_usd += cost_usd(tokens_in, tokens_out)
        self.model = model
        self.simulated_usage = self.simulated_usage or simulated

    def to_dict(self) -> dict:
        d = asdict(self)
        # Offline latency is not model latency, so a throughput number would be meaningless.
        d["tokens_per_sec"] = 0.0 if self.simulated_usage else round(self.tokens_per_sec, 1)
        return d


@dataclass
class Trace:
    ticket_id: str
    trace_id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    spans: list[Span] = field(default_factory=list)
    _t0: float = field(default_factory=time.perf_counter)

    @contextmanager
    def span(self, agent: str, attempt: int = 1, **inputs):
        s = Span(agent=agent, attempt=attempt, input=inputs,
                 started_at=datetime.now(timezone.utc).isoformat(timespec="milliseconds"))
        t = time.perf_counter()
        try:
            yield s
        except Exception as e:  # recorded, then re-raised
            s.error = f"{type(e).__name__}: {e}"
            raise
        finally:
            s.latency_ms = round((time.perf_counter() - t) * 1000, 2)
            self.spans.append(s)

    def totals(self) -> dict:
        tin = sum(s.tokens_in for s in self.spans)
        tout = sum(s.tokens_out for s in self.spans)
        return {
            "tokens_in": tin, "tokens_out": tout,
            "cost_usd": round(sum(s.cost_usd for s in self.spans), 6),
            "latency_ms": round((time.perf_counter() - self._t0) * 1000, 2),
            "llm_calls": sum(s.llm_calls for s in self.spans),
            "simulated_usage": any(s.simulated_usage for s in self.spans),
            "latency_by_agent_ms": {a: round(sum(s.latency_ms for s in self.spans if s.agent == a), 2)
                                    for a in dict.fromkeys(s.agent for s in self.spans)},
        }
