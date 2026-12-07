"""Policy registry: front-matter of every policy doc (id, title, version, categories, structured facts).

Numbers that drive decisions (TATs, limits, windows) live in each policy's front-matter `facts` block, next to
the prose and tables that explain them. Retrieval finds the policy and cites the text; the *numbers* used in
decisions and guardrails are read from these structured facts, never parsed out of LLM output.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from app.config import settings


def split_front_matter(raw: str) -> tuple[dict, str]:
    if raw.startswith("---"):
        _, fm, body = raw.split("---", 2)
        return yaml.safe_load(fm) or {}, body.strip()
    return {}, raw


@lru_cache(maxsize=1)
def load_registry(policies_dir: str | None = None) -> dict[str, dict]:
    reg = {}
    for p in sorted(Path(policies_dir or settings.policies_dir).glob("*.md")):
        meta, body = split_front_matter(p.read_text(encoding="utf-8"))
        meta["file"] = p.name
        meta["body"] = body
        meta.setdefault("facts", {})
        reg[meta["policy_id"]] = meta
    return reg


def policy(pid: str) -> dict:
    return load_registry()[pid]


def facts(pid: str) -> dict:
    return load_registry().get(pid, {}).get("facts", {}) or {}
