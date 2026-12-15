"""Ingest: parse policy markdown -> chunks with metadata.

Chunking strategy
  * One chunk per `##` section, prefixed with "policy title > section" so a chunk is self-describing.
  * Long sections are split on paragraph boundaries (~900 chars, 1-paragraph overlap).
Tables and numbers
  * A table is never split: it stays inside its section chunk, so header and values travel together.
  * Each table row is *also* emitted as its own `table_row` chunk, linearised as "Header: value; ..." with the
    table's caption. Row-level chunks match specific questions ("card reversal time") much better than a
    whole table, and they still cite the same section.
  * Indian-format amounts are normalised in the text that gets embedded ("₹1,00,000" -> "₹1,00,000 (100000 INR)")
    so "100000", "1 lakh" style queries and lexical matching both work. The original text is kept for citation.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from app.rag.registry import load_registry

AMOUNT = re.compile(r"₹\s?([\d,]+)")


def normalise_numbers(text: str) -> str:
    def rep(m: re.Match) -> str:
        n = m.group(1).replace(",", "")
        return f"{m.group(0)} ({n} INR)" if n.isdigit() else m.group(0)
    return AMOUNT.sub(rep, text)


@dataclass
class Chunk:
    chunk_id: str
    policy_id: str
    title: str
    version: str
    effective_date: str
    categories: list[str]
    section: str
    chunk_type: str  # text | table_row
    text: str  # what we cite / show
    embed_text: str = field(default="")  # what we embed

    def to_dict(self) -> dict:
        return asdict(self)


def _sections(body: str) -> list[tuple[str, str]]:
    out, head, buf = [], "Overview", []
    for line in body.splitlines():
        if line.startswith("## "):
            if "".join(buf).strip():
                out.append((head, "\n".join(buf).strip()))
            head, buf = line[3:].strip(), []
        elif line.startswith("# "):
            continue
        else:
            buf.append(line)
    if "".join(buf).strip():
        out.append((head, "\n".join(buf).strip()))
    return out


def _table_rows(section_text: str) -> list[str]:
    rows, header = [], None
    for line in section_text.splitlines():
        s = line.strip()
        if not (s.startswith("|") and s.endswith("|")):
            header = None if not s else header
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
            continue
        if header is None:
            header = cells
            continue
        rows.append("; ".join(f"{h}: {v}" for h, v in zip(header, cells)))
    return rows


def _split_long(text: str, limit: int = 900) -> list[str]:
    if len(text) <= limit:
        return [text]
    paras, parts, cur = text.split("\n\n"), [], []
    for p in paras:
        if cur and len("\n\n".join(cur + [p])) > limit:
            parts.append("\n\n".join(cur))
            cur = cur[-1:]  # overlap one paragraph
        cur.append(p)
    if cur:
        parts.append("\n\n".join(cur))
    return parts


def build_chunks() -> list[Chunk]:
    chunks: list[Chunk] = []
    for pid, meta in load_registry().items():
        base = dict(policy_id=pid, title=meta["title"], version=str(meta["version"]),
                    effective_date=str(meta["effective_date"]), categories=list(meta.get("categories", [])))
        for si, (section, text) in enumerate(_sections(meta["body"])):
            prefix = f"{meta['title']} > {section}"
            for pi, part in enumerate(_split_long(text)):
                c = Chunk(chunk_id=f"{pid}-s{si}-{pi}", section=section, chunk_type="text",
                          text=part, embed_text=normalise_numbers(f"{prefix}\n{part}"), **base)
                chunks.append(c)
            for ri, row in enumerate(_table_rows(text)):
                chunks.append(Chunk(chunk_id=f"{pid}-s{si}-r{ri}", section=section, chunk_type="table_row",
                                    text=row, embed_text=normalise_numbers(f"{prefix} (table row)\n{row}"), **base))
    return chunks
