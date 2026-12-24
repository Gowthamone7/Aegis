"""
EKA Hybrid Vector + BM25 Store (True Parallel Hybrid RAG + RRF)

Primary backend: ChromaDB HTTP client (Docker).
Fallback: in-memory dict store when ChromaDB is unreachable.

hybrid_search runs independently across the full tenant corpus:
  1. Dense vector cosine similarity (using configured embedder)
  2. BM25Okapi lexical scoring (regex + CamelCase tokenization, clamped >= 0)
  3. Reciprocal Rank Fusion (RRF, k=60) to combine rankings

Escalation gating uses a calibrated relevance score (max of positive semantic
cosine and saturated BM25 signal), NOT the raw RRF magnitude.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rank_bm25 import BM25Okapi  # type: ignore

from .config import settings
from .embeddings import get_embedder, cosine_similarity

log = logging.getLogger(__name__)

_RRF_K = 60
_BM25_SATURATION_K = 2.0
_BM25_STOPWORDS = frozenset({
    "on", "in", "the", "at", "to", "for", "of", "a", "an", "is", "and", "or",
    "by", "as", "be", "it", "no", "not", "this", "that", "with", "from",
    "error", "info", "warn", "warning", "debug", "fatal", "trace",
    "failed", "failure", "exception", "log", "logs",
})


# ─────────────────────────── tokenization ───────────────────────────────────

def tokenize_for_bm25(text: str) -> list[str]:
    """
    Tokenize logs/runbooks for BM25:
    - Extracts [a-z0-9_]+ tokens (splitting dots, colons, punctuation).
    - Also splits CamelCase / acronym boundaries so OutOfMemoryError matches
      both 'outofmemoryerror' and 'out'/'memory'.
    - Filters common English stopwords and generic CI log-level boilerplate.
    """
    if not text:
        return []
    base_tokens = [t for t in re.findall(r"[a-z0-9_]+", text.lower()) if t not in _BM25_STOPWORDS]
    decamel = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    decamel = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", decamel)
    split_tokens = [t for t in re.findall(r"[a-z0-9_]+", decamel.lower()) if t not in _BM25_STOPWORDS]
    base_set = set(base_tokens)
    return base_tokens + [t for t in split_tokens if t not in base_set]


# ─────────────────────────── result type ─────────────────────────────────────

@dataclass
class SearchResult:
    id: str
    text: str
    metadata: dict[str, Any]
    score: float
    escalate: bool = False
    raw_semantic_score: float = 0.0
    bm25_score: float = 0.0
    rrf_score: float = 0.0


# ─────────────────────────── in-memory fallback store ─────────────────────────

class _InMemoryStore:
    """Simple dict-backed store used when ChromaDB is unreachable."""

    def __init__(self) -> None:
        # {collection_name: {doc_id: {text, embedding, metadata}}}
        self._data: dict[str, dict[str, dict[str, Any]]] = {}

    def _col(self, name: str) -> dict[str, dict[str, Any]]:
        return self._data.setdefault(name, {})

    def upsert(
        self,
        collection: str,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict[str, Any]],
    ) -> None:
        col = self._col(collection)
        for doc_id, emb, doc, meta in zip(ids, embeddings, documents, metadatas):
            col[doc_id] = {"text": doc, "embedding": emb, "metadata": meta}

    def query(
        self,
        collection: str,
        query_embedding: list[float],
        n: int,
    ) -> list[dict[str, Any]]:
        col = self._col(collection)
        if not col:
            return []
        scored = [
            {
                "id": doc_id,
                "text": item["text"],
                "metadata": item["metadata"],
                "score": cosine_similarity(query_embedding, item["embedding"]),
            }
            for doc_id, item in col.items()
        ]
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:n]

    def get_all(self, collection: str) -> list[dict[str, Any]]:
        col = self._col(collection)
        return [
            {"id": k, "text": v["text"], "metadata": v["metadata"]}
            for k, v in col.items()
        ]


# ─────────────────────────── HybridStore ──────────────────────────────────────

class HybridStore:
    """
    Wraps ChromaDB HttpClient with graceful fallback to _InMemoryStore.
    """

    def __init__(self, embedder=None, auto_load: bool = True) -> None:
        self._chroma = None
        self._fallback = _InMemoryStore()
        self._using_fallback = False
        self._embedder = embedder or get_embedder()
        self._init_chroma(auto_load=auto_load)

    def _init_chroma(self, auto_load: bool = True) -> None:
        try:
            import chromadb  # type: ignore

            self._chroma = chromadb.HttpClient(
                host=settings.chroma_host,
                port=settings.chroma_port,
            )
            # Ping to verify connectivity
            self._chroma.heartbeat()
            log.info(
                "ChromaDB connected at %s:%s",
                settings.chroma_host,
                settings.chroma_port,
            )
        except Exception as exc:
            log.warning(
                "ChromaDB unreachable (%s) — using in-memory fallback.", exc
            )
            self._chroma = None
            self._using_fallback = True
            if auto_load:
                self._auto_load_patterns()

    def _auto_load_patterns(self) -> None:
        """Auto-loads patterns from data/patterns/ if in-memory store is empty."""
        try:
            data_dir = Path(__file__).resolve().parent.parent.parent / "data"
            patterns_root = data_dir / "patterns"
            if not patterns_root.exists():
                return
            for tenant_dir in patterns_root.iterdir():
                if not tenant_dir.is_dir():
                    continue
                tenant = tenant_dir.name
                docs = []
                for jf in sorted(tenant_dir.glob("*.json")):
                    try:
                        d = json.loads(jf.read_text(encoding="utf-8"))
                        d.setdefault("page", 1)
                        d.setdefault("pdf_name", jf.stem)
                        docs.append({
                            "id": d["id"],
                            "text": d["text"],
                            "metadata": {
                                "title": d.get("title", ""),
                                "page": d["page"],
                                "pdf_name": d["pdf_name"],
                                "tenant": tenant,
                            },
                        })
                    except Exception:
                        pass
                if docs:
                    # Single batch embedding happens inside add_documents()
                    self.add_documents(tenant, docs)
                    log.info(
                        "Auto-loaded %d patterns for tenant %s into in-memory store",
                        len(docs), tenant,
                    )
        except Exception as e:
            log.warning("Could not auto-load patterns: %s", e)

    def _collection_name(self, tenant: str) -> str:
        safe = "".join(c if c.isalnum() or c == "_" else "_" for c in tenant)
        return f"{safe}_patterns"

    def _get_or_create_chroma_collection(self, name: str):
        assert self._chroma is not None
        return self._chroma.get_or_create_collection(
            name=name,
            metadata={"hnsw:space": "cosine"},
        )

    def _get_full_corpus(self, col_name: str) -> list[dict[str, Any]]:
        if not self._using_fallback and self._chroma is not None:
            try:
                col = self._get_or_create_chroma_collection(col_name)
                result = col.get(include=["documents", "metadatas"])
                ids_list = result.get("ids", []) or []
                docs_list = result.get("documents", []) or []
                metas_list = result.get("metadatas", []) or []
                return [
                    {"id": doc_id, "text": doc, "metadata": meta or {}}
                    for doc_id, doc, meta in zip(ids_list, docs_list, metas_list)
                ]
            except Exception as exc:
                log.warning("ChromaDB corpus fetch failed (%s) — falling back to memory.", exc)
                self._using_fallback = True
        return self._fallback.get_all(col_name)

    # ── Public API ─────────────────────────────────────────────────────────────

    def add_documents(self, tenant: str, docs: list[dict[str, Any]]) -> None:
        """
        docs: list of {id, text, metadata}
        """
        if not docs:
            return

        col_name = self._collection_name(tenant)
        texts = [d["text"] for d in docs]
        ids = [d["id"] for d in docs]
        metadatas = [d.get("metadata", {}) for d in docs]
        embeddings = self._embedder.embed_batch(texts)

        if self._using_fallback or self._chroma is None:
            self._fallback.upsert(col_name, ids, embeddings, texts, metadatas)
            return

        try:
            col = self._get_or_create_chroma_collection(col_name)
            col.upsert(
                ids=ids,
                embeddings=embeddings,
                documents=texts,
                metadatas=metadatas,
            )
        except Exception as exc:
            log.warning("ChromaDB write failed (%s) — falling back to memory.", exc)
            self._using_fallback = True
            self._fallback.upsert(col_name, ids, embeddings, texts, metadatas)

    def hybrid_search(
        self, tenant: str, query: str, n: int = 5, top_k: int | None = None
    ) -> list[SearchResult]:
        """
        True parallel hybrid search over the full tenant corpus:
          - Dense vector cosine similarity
          - BM25Okapi lexical scoring (regex + CamelCase tokenization, clamped >= 0)
          - Reciprocal Rank Fusion (RRF, k=60)
        Escalation uses calibrated relevance (not raw RRF magnitude).
        """
        if top_k is not None:
            n = top_k

        col_name = self._collection_name(tenant)
        corpus_items = self._get_full_corpus(col_name)
        if not corpus_items:
            return []

        docs_by_id: dict[str, dict[str, Any]] = {item["id"]: item for item in corpus_items}
        corpus_size = len(corpus_items)
        t_partial = settings.t_partial

        # ── 1. Independent dense vector retrieval across full tenant corpus ───
        query_embedding = self._embedder.embed(query)
        sem_results: list[dict[str, Any]] = []

        if not self._using_fallback and self._chroma is not None:
            try:
                col = self._get_or_create_chroma_collection(col_name)
                result = col.query(
                    query_embeddings=[query_embedding],
                    n_results=corpus_size,
                    include=["documents", "metadatas", "distances"],
                )
                docs_list = result.get("documents", [[]])[0]
                ids_list = result.get("ids", [[]])[0]
                metas_list = result.get("metadatas", [[]])[0]
                dists_list = result.get("distances", [[]])[0]

                for doc_id, doc, meta, dist in zip(
                    ids_list, docs_list, metas_list, dists_list
                ):
                    score = 1.0 - float(dist)
                    sem_results.append(
                        {"id": doc_id, "text": doc, "metadata": meta or {}, "score": score}
                    )
            except Exception as exc:
                log.warning("ChromaDB query failed (%s) — falling back to memory.", exc)
                self._using_fallback = True

        if self._using_fallback or self._chroma is None:
            sem_results = self._fallback.query(col_name, query_embedding, corpus_size)

        sem_scores: dict[str, float] = {item["id"]: float(item["score"]) for item in sem_results}
        vec_ranks: dict[str, int] = {
            item["id"]: rank for rank, item in enumerate(sem_results, start=1)
        }

        # ── 2. Independent BM25Okapi retrieval across full tenant corpus ──────
        tokenized_corpus = [tokenize_for_bm25(item["text"]) for item in corpus_items]
        query_tokens = tokenize_for_bm25(query)
        bm25_scores: dict[str, float] = {}

        if query_tokens and any(tokenized_corpus):
            bm25 = BM25Okapi(tokenized_corpus)
            raw_scores = bm25.get_scores(query_tokens)
            for item, raw_s in zip(corpus_items, raw_scores):
                # Clamp negative BM25 IDF artifacts on small corpora to 0.0
                bm25_scores[item["id"]] = max(0.0, float(raw_s))
        else:
            for item in corpus_items:
                bm25_scores[item["id"]] = 0.0

        bm25_ranked = [
            doc_id
            for doc_id, sc in sorted(bm25_scores.items(), key=lambda kv: kv[1], reverse=True)
            if sc > 0.0
        ]
        bm25_ranks: dict[str, int] = {
            doc_id: rank for rank, doc_id in enumerate(bm25_ranked, start=1)
        }

        # ── 3. Reciprocal Rank Fusion (RRF, k=60) + calibrated relevance ──────
        fused: list[SearchResult] = []
        for doc_id, item in docs_by_id.items():
            raw_sem = sem_scores.get(doc_id, 0.0)
            bm25_s = bm25_scores.get(doc_id, 0.0)

            rrf = 0.0
            if doc_id in vec_ranks:
                rrf += 1.0 / (_RRF_K + vec_ranks[doc_id])
            if doc_id in bm25_ranks:
                rrf += 1.0 / (_RRF_K + bm25_ranks[doc_id])

            bm25_signal = bm25_s / (bm25_s + _BM25_SATURATION_K) if bm25_s > 0.0 else 0.0
            calibrated_score = min(1.0, max(max(0.0, raw_sem), bm25_signal))
            escalate = calibrated_score < t_partial

            fused.append(
                SearchResult(
                    id=doc_id,
                    text=item["text"],
                    metadata=item["metadata"],
                    score=calibrated_score,
                    escalate=escalate,
                    raw_semantic_score=raw_sem,
                    bm25_score=bm25_s,
                    rrf_score=rrf,
                )
            )

        fused.sort(key=lambda r: (r.rrf_score, r.score, r.raw_semantic_score), reverse=True)
        return fused[:n]

    @property
    def is_using_fallback(self) -> bool:
        return self._using_fallback


# ─────────────────────────── singleton ───────────────────────────────────────

_store_instance: HybridStore | None = None


def reset_store() -> None:
    """Clear the cached HybridStore singleton (used when switching embedders in tests/evals)."""
    global _store_instance
    _store_instance = None


def get_store() -> HybridStore:
    global _store_instance
    if _store_instance is None:
        _store_instance = HybridStore()
    return _store_instance
