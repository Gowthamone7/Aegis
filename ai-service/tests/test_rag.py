"""
Unit tests for EKA Hybrid RAG (Zero-Centered Hashing, BM25 Tokenization,
True Parallel Dense + BM25 + RRF Fusion, Tenant Isolation, and Escalation).
"""
from __future__ import annotations

import statistics

from eka.embeddings import EmbeddingProvider, HashingEmbedder, cosine_similarity
from eka.store import HybridStore, tokenize_for_bm25


class _StubEmbedder(EmbeddingProvider):
    """Deterministic test embedder mapping exact texts to fixed vectors."""

    def __init__(self, vectors: dict[str, list[float]], default: list[float]) -> None:
        self._vectors = vectors
        self._default = default

    @property
    def dim(self) -> int:
        return len(self._default)

    def embed(self, text: str) -> list[float]:
        return self._vectors.get(text, self._default)


def test_hashing_embedder_is_zero_centered():
    emb = HashingEmbedder()
    pairs = [
        ("java.lang.OutOfMemoryError: Java heap space", "xyzzy123 unknown cosmic ray bit flip"),
        ("npm error MODULE_NOT_FOUND lodash", "database deadlock on transaction 7291"),
        ("listen EADDRINUSE :::3000", "SSL handshake PKIX path building failed"),
        ("build exceeded 45 minutes timeout", "segmentation fault in numpy core"),
        ("missing required env DATABASE_URL", "unrelated alpha beta gamma delta"),
    ]
    sims = [cosine_similarity(emb.embed(a), emb.embed(b)) for a, b in pairs]
    avg_sim = statistics.mean(sims)
    assert abs(avg_sim) < 0.25, f"Expected near-zero average cosine similarity, got {avg_sim}"
    assert max(sims) < 0.40, f"Expected low max similarity for unrelated strings, got {max(sims)}"


def test_bm25_tokenization_handles_java_exceptions_and_camelcase():
    tokens = tokenize_for_bm25("ERROR java.lang.OutOfMemoryError: Java heap space")
    for expected in ("java", "lang", "outofmemoryerror", "out", "memory", "heap", "space"):
        assert expected in tokens
    for filtered in ("error", "of"):
        assert filtered not in tokens


def test_hybrid_rag_reciprocal_recall():
    """
    BM25 rescues a keyword match ranked LAST by dense vector, AND
    dense vector rescues a semantic match with ZERO keyword overlap.
    """
    doc_kw_only = "Exact code ERR_FOOBAR_999 occurs in subsystem alpha"
    doc_sem_only = "Process terminated because RAM quota was completely exhausted"
    doc_noise = "Completely irrelevant calendar scheduling note"

    # Dense vectors put doc_sem_only FIRST, doc_noise SECOND, doc_kw_only LAST.
    embedder = _StubEmbedder(
        vectors={
            doc_sem_only: [1.0, 0.0],
            doc_noise: [0.3, 0.95],
            doc_kw_only: [-1.0, 0.0],
        },
        default=[1.0, 0.0],
    )
    store = HybridStore(embedder=embedder, auto_load=False)
    store._chroma = None
    store._using_fallback = True
    store.add_documents(
        "acme",
        [
            {"id": "kw-doc", "text": doc_kw_only, "metadata": {"tenant": "acme"}},
            {"id": "sem-doc", "text": doc_sem_only, "metadata": {"tenant": "acme"}},
            {"id": "noise-doc", "text": doc_noise, "metadata": {"tenant": "acme"}},
        ],
    )

    # Query has exact keyword ERR_FOOBAR_999 (favors kw-doc via BM25)
    # and vector [1.0, 0.0] (favors sem-doc via dense vector, puts kw-doc last).
    results = store.hybrid_search("acme", "ERR_FOOBAR_999", top_k=3)
    top_two_ids = {results[0].id, results[1].id}
    assert top_two_ids == {"kw-doc", "sem-doc"}
    assert results[2].id == "noise-doc"

    by_id = {r.id: r for r in results}
    assert by_id["kw-doc"].bm25_score > 0.0
    assert by_id["kw-doc"].raw_semantic_score == -1.0
    assert by_id["sem-doc"].bm25_score == 0.0
    assert by_id["sem-doc"].raw_semantic_score == 1.0
    assert by_id["noise-doc"].bm25_score == 0.0


def test_tenant_isolation_between_acme_and_globex():
    store = HybridStore(embedder=HashingEmbedder(), auto_load=True)
    acme_results = store.hybrid_search("acme", "java.lang.OutOfMemoryError: Java heap space", top_k=5)
    globex_results = store.hybrid_search("globex", "java.lang.OutOfMemoryError: Java heap space", top_k=5)

    assert len(acme_results) > 0
    assert len(globex_results) > 0
    assert all(r.id.startswith("acme-") for r in acme_results)
    assert all(r.metadata.get("tenant") == "acme" for r in acme_results)
    assert all(r.id.startswith("globex-") for r in globex_results)
    assert all(r.metadata.get("tenant") == "globex" for r in globex_results)


def test_nonsense_query_triggers_escalation():
    store = HybridStore(embedder=HashingEmbedder(), auto_load=True)
    results = store.hybrid_search(
        "acme",
        "xyzzy123 unknown cosmic ray bit flip on hardware bus 0x99",
        top_k=3,
    )
    assert len(results) > 0
    # Tiny incidental stopword overlap (e.g. "on") must stay negligible and escalate=True
    assert all(r.bm25_score < 1.0 for r in results)
    assert all(r.score < 0.60 for r in results)
    assert all(r.escalate is True for r in results)
