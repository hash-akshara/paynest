"""Central configuration. Everything is read from environment variables so no secret lives in the repo."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    # LLM provider: "gemini" (Gemini API key from AI Studio, has a free tier), "vertex" (Gemini on Vertex AI)
    # or "offline" (deterministic, no network, for tests/CI).
    llm_provider: str = _env("LLM_PROVIDER", "offline")
    gcp_project: str = _env("GOOGLE_CLOUD_PROJECT", "")
    gcp_location: str = _env("GOOGLE_CLOUD_LOCATION", "us-central1")
    model: str = (_env("GEMINI_MODEL", "gemini-3.5-flash-lite") if _env("LLM_PROVIDER", "offline") == "gemini"
                  else _env("VERTEX_MODEL", "gemini-2.5-flash"))
    gemini_api_key: str = field(default=_env("GEMINI_API_KEY", ""), repr=False)
    gemini_rpm: float = float(_env("GEMINI_RPM", "8"))  # stay under the free tier's requests-per-minute limit
    embedding_model: str = _env("VERTEX_EMBEDDING_MODEL", "text-embedding-005")
    # USD per 1M tokens. Defaults are placeholders; set them to the current Vertex price sheet.
    price_in_per_m: float = float(_env("PRICE_INPUT_PER_M_USD", "0.30"))
    price_out_per_m: float = float(_env("PRICE_OUTPUT_PER_M_USD", "2.50"))

    db_path: Path = Path(_env("DB_PATH", str(ROOT / "data" / "paynest.db")))
    policies_dir: Path = Path(_env("POLICIES_DIR", str(ROOT / "data" / "policies")))
    index_dir: Path = Path(_env("INDEX_DIR", str(ROOT / "data" / "index")))

    # Guardrails
    auto_approval_limit_inr: float = float(_env("AUTO_APPROVAL_LIMIT_INR", "5000"))
    min_confidence: float = float(_env("MIN_CONFIDENCE", "0.6"))
    min_retrieval_score: float = float(_env("MIN_RETRIEVAL_SCORE", "0.12"))
    max_reviewer_retries: int = int(_env("MAX_REVIEWER_RETRIES", "2"))
    enable_reviewer: bool = _env("ENABLE_REVIEWER", "true").lower() == "true"

    # The synthetic data is generated relative to this instant so the eval is reproducible.
    reference_now: str = _env("REFERENCE_NOW", "2026-11-20T12:00:00")

    def now(self) -> datetime:
        return datetime.fromisoformat(self.reference_now)


settings = Settings()
