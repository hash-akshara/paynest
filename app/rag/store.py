"""Embeddings + a small vector store.

Embedders
  VertexEmbedder  text-embedding model on Vertex AI (RETRIEVAL_DOCUMENT / RETRIEVAL_QUERY task types).
  LocalEmbedder   TF-IDF (word 1-2 grams + char 3-5 grams), no network. Used offline / in CI.

Store
  A numpy matrix of L2-normalised vectors + chunk metadata in JSON, cosine similarity, optional metadata
  filter. ~150 chunks does not need a vector database; the interface (add/search/filter) is the same one you
  would put in front of Vertex AI Vector Search or pgvector when the corpus grows.
"""
from __future__ import annotations

import json
import pickle
import threading
from pathlib import Path

import numpy as np

from app.config import settings
from app.rag.ingest import Chunk, build_chunks, normalise_numbers


class LocalEmbedder:
    name = "local-tfidf"
    default_min_score = 0.12

    def __init__(self) -> None:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.pipeline import FeatureUnion
        self.vec = FeatureUnion([
            ("w", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english")),
            ("c", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)),
        ])

    def fit(self, texts: list[str]) -> None:
        self.vec.fit(texts)

    def embed(self, texts: list[str], query: bool = False) -> np.ndarray:
        return np.asarray(self.vec.transform(texts).todense(), dtype=np.float32)


class VertexEmbedder:
    name = "vertex"
    default_min_score = 0.55

    def __init__(self) -> None:
        from google import genai
        if not settings.gcp_project:
            raise RuntimeError("GOOGLE_CLOUD_PROJECT is not set")
        self.client = genai.Client(vertexai=True, project=settings.gcp_project, location=settings.gcp_location)

    def fit(self, texts: list[str]) -> None:
        pass

    def embed(self, texts: list[str], query: bool = False) -> np.ndarray:
        from google.genai import types
        out = []
        for i in range(0, len(texts), 50):
            r = self.client.models.embed_content(
                model=settings.embedding_model, contents=texts[i:i + 50],
                config=types.EmbedContentConfig(task_type="RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT"))
            out.extend(e.values for e in r.embeddings)
        return np.asarray(out, dtype=np.float32)


def _normalise(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1
    return m / n


class VectorStore:
    def __init__(self, embedder, chunks: list[dict], vectors: np.ndarray):
        self.embedder, self.chunks, self.vectors = embedder, chunks, vectors

    @property
    def min_score(self) -> float:
        return settings.min_retrieval_score if self.embedder.name == "local-tfidf" else self.embedder.default_min_score

    def search(self, query: str, k: int = 6, categories: list[str] | None = None,
               policy_ids: list[str] | None = None) -> list[dict]:
        q = _normalise(self.embedder.embed([normalise_numbers(query)], query=True))[0]
        scores = self.vectors @ q
        idx = np.argsort(-scores)
        hits = []
        for i in idx:
            c = self.chunks[i]
            if categories and not set(categories) & set(c["categories"]):
                continue
            if policy_ids and c["policy_id"] not in policy_ids:
                continue
            hits.append({**{k2: v for k2, v in c.items() if k2 != "embed_text"}, "score": round(float(scores[i]), 4)})
            if len(hits) >= k:
                break
        return hits


def _embedder():
    return VertexEmbedder() if settings.llm_provider == "vertex" else LocalEmbedder()


def build_index(index_dir: Path | None = None) -> VectorStore:
    index_dir = Path(index_dir or settings.index_dir)
    chunks = build_chunks()
    emb = _embedder()
    texts = [c.embed_text for c in chunks]
    emb.fit(texts)
    vecs = _normalise(emb.embed(texts))
    index_dir.mkdir(parents=True, exist_ok=True)
    np.save(index_dir / f"vectors_{emb.name}.npy", vecs)
    (index_dir / f"chunks_{emb.name}.json").write_text(json.dumps([c.to_dict() for c in chunks], ensure_ascii=False, indent=1))
    if isinstance(emb, LocalEmbedder):
        with open(index_dir / "local_embedder.pkl", "wb") as f:
            pickle.dump(emb.vec, f)
    return VectorStore(emb, [c.to_dict() for c in chunks], vecs)


_store: VectorStore | None = None
_store_lock = threading.Lock()


def get_store() -> VectorStore:
    global _store
    if _store is not None:
        return _store
    with _store_lock:
        if _store is not None:
            return _store
        d = Path(settings.index_dir)
        name = "vertex" if settings.llm_provider == "vertex" else "local-tfidf"
        vp, cp = d / f"vectors_{name}.npy", d / f"chunks_{name}.json"
        if vp.exists() and cp.exists():
            if name == "local-tfidf":
                emb = LocalEmbedder()
                with open(d / "local_embedder.pkl", "rb") as f:
                    emb.vec = pickle.load(f)
            else:
                emb = VertexEmbedder()
            _store = VectorStore(emb, json.loads(cp.read_text()), np.load(vp))
        else:
            _store = build_index(d)
        return _store


if __name__ == "__main__":
    s = build_index()
    print(f"indexed {len(s.chunks)} chunks with {s.embedder.name}")
    for q in ["card payment failed money debited when will I get it back", "UPI limit per day 1 lakh"]:
        print(q, [(h["chunk_id"], h["score"]) for h in s.search(q, k=3)])
