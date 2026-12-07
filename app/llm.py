"""LLM access layer.

Two providers behind one interface:
  vertex   Gemini on Vertex AI via the google-genai SDK, JSON-mode structured output, real token usage.
  offline  No network. Each agent supplies a deterministic fallback; token usage is *estimated* from the exact
           prompt that would have been sent (marked simulated), so cost/latency plumbing is testable in CI.

Every call goes through `call_llm`, which records usage on the current tracing Span.
"""
from __future__ import annotations

import json
import time
from typing import Callable, TypeVar

from pydantic import BaseModel

from app.config import settings
from app.tracing import Span

T = TypeVar("T", bound=BaseModel)


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class VertexLLM:
    live = True

    def __init__(self) -> None:
        from google import genai  # imported lazily so offline mode needs no GCP libs at runtime

        if not settings.gcp_project:
            raise RuntimeError("GOOGLE_CLOUD_PROJECT is not set")
        self.client = genai.Client(vertexai=True, project=settings.gcp_project, location=settings.gcp_location)
        self.model = settings.model

    def generate(self, system: str, prompt: str, schema: type[T]) -> tuple[T, int, int, float]:
        from google.genai import types

        cfg = types.GenerateContentConfig(
            system_instruction=system, temperature=0.0, response_mime_type="application/json",
            response_schema=schema)
        last_err: Exception | None = None
        for attempt in range(3):
            t = time.perf_counter()
            try:
                resp = self.client.models.generate_content(model=self.model, contents=prompt, config=cfg)
                ms = (time.perf_counter() - t) * 1000
                um = resp.usage_metadata
                parsed = resp.parsed if isinstance(resp.parsed, schema) else schema.model_validate_json(resp.text)
                return parsed, um.prompt_token_count or 0, um.candidates_token_count or 0, ms
            except Exception as e:  # transient errors / malformed JSON -> retry with backoff
                last_err = e
                time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"Vertex call failed after retries: {last_err}")


_client: VertexLLM | None = None


def get_llm() -> VertexLLM | None:
    global _client
    if settings.llm_provider != "vertex":
        return None
    if _client is None:
        _client = VertexLLM()
    return _client


def call_llm(span: Span, system: str, prompt: str, schema: type[T], offline: Callable[[], T]) -> T:
    """Run one structured LLM call (or its offline fallback) and record usage on the span."""
    llm = get_llm()
    if llm is not None:
        out, tin, tout, ms = llm.generate(system, prompt, schema)
        span.add_usage(tin, tout, ms, llm.model, simulated=False)
        return out
    t = time.perf_counter()
    out = offline()
    ms = (time.perf_counter() - t) * 1000
    span.add_usage(estimate_tokens(system + prompt), estimate_tokens(out.model_dump_json()), ms,
                   f"offline-sim({settings.model})", simulated=True)
    return out


def compact(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)
