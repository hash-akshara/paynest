"""LLM access layer.

Three providers behind one interface:
  gemini   Gemini API with an AI Studio key (free tier). Throttled, and every response is cached on disk, so an
           eval that hits the daily limit can be rerun the next day and continues where it stopped.
  vertex   Gemini on Vertex AI via the google-genai SDK, JSON-mode structured output, real token usage.
  offline  No network. Each agent supplies a deterministic fallback; token usage is *estimated* from the exact
           prompt that would have been sent (marked simulated), so cost/latency plumbing is testable in CI.

Every call goes through `call_llm`, which records usage on the current tracing Span.
"""
from __future__ import annotations

import hashlib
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


class GeminiLLM:
    live = True

    def __init__(self) -> None:
        from google import genai

        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not set")
        self.client = genai.Client(api_key=settings.gemini_api_key)
        self.model = settings.model
        self.cache_dir = settings.index_dir / "llm_cache"  # under data/index, which is git-ignored
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._last_call = 0.0

    def generate(self, system: str, prompt: str, schema: type[T]) -> tuple[T, int, int, float]:
        from google.genai import errors, types

        key = hashlib.sha256("\0".join([self.model, schema.__name__, system, prompt]).encode()).hexdigest()
        path = self.cache_dir / f"{key}.json"
        if path.exists():
            c = json.loads(path.read_text(encoding="utf-8"))
            return schema.model_validate(c["output"]), c["tokens_in"], c["tokens_out"], c["ms"]

        cfg = types.GenerateContentConfig(
            system_instruction=system, temperature=0.0, response_mime_type="application/json",
            response_schema=schema)
        last_err: Exception | None = None
        for attempt in range(4):
            time.sleep(max(0.0, self._last_call + 60 / settings.gemini_rpm - time.monotonic()))
            self._last_call = time.monotonic()
            t = time.perf_counter()
            try:
                resp = self.client.models.generate_content(model=self.model, contents=prompt, config=cfg)
                ms = (time.perf_counter() - t) * 1000
                out = resp.parsed if isinstance(resp.parsed, schema) else schema.model_validate_json(resp.text)
            except errors.APIError as e:
                if e.code not in (429, 500, 502, 503, 504):
                    raise  # bad key or unknown model: retrying will not help
                last_err = e
                time.sleep(20 * (attempt + 1))
                continue
            except ValueError as e:  # malformed JSON
                last_err = e
                continue
            um = resp.usage_metadata
            tin, tout = um.prompt_token_count or 0, um.candidates_token_count or 0
            path.write_text(json.dumps({"output": out.model_dump(mode="json"), "tokens_in": tin, "tokens_out": tout,
                                        "ms": ms}, ensure_ascii=False), encoding="utf-8")
            return out, tin, tout, ms
        raise RuntimeError(f"Gemini call failed after retries. If this is the daily limit, rerun the same command "
                           f"tomorrow; finished calls are cached. Last error: {last_err}")


_client: VertexLLM | GeminiLLM | None = None


def get_llm() -> VertexLLM | GeminiLLM | None:
    global _client
    if settings.llm_provider not in ("vertex", "gemini"):
        return None
    if _client is None:
        _client = GeminiLLM() if settings.llm_provider == "gemini" else VertexLLM()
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
