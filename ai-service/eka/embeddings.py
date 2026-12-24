"""
EKA Embedding Providers
  - hashing: SHA-256 → 128-dim zero-centered float vector (zero deps beyond stdlib)
  - ollama: nomic-embed-text via local Ollama /api/embed (or /api/embeddings fallback)
  - fastembed: BAAI/bge-small-en-v1.5 via fastembed (ONNX, Python 3.14 safe)

cosine_similarity(a, b) → float is exported from here.
"""
from __future__ import annotations

import hashlib
import logging
import math
from abc import ABC, abstractmethod
from typing import List, Optional

import httpx

from .config import settings

log = logging.getLogger(__name__)


def _l2_normalize(vec: List[float]) -> List[float]:
    magnitude = math.sqrt(sum(v * v for v in vec))
    if magnitude == 0.0:
        return [0.0] * len(vec)
    return [v / magnitude for v in vec]


# ─────────────────────────── cosine similarity ───────────────────────────────

def cosine_similarity(a: List[float], b: List[float]) -> float:
    """Return cosine similarity in [−1, 1]. Returns 0.0 for zero vectors."""
    if len(a) != len(b):
        raise ValueError(f"Vector length mismatch: {len(a)} vs {len(b)}")
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = math.sqrt(sum(x * x for x in a))
    mag_b = math.sqrt(sum(y * y for y in b))
    if mag_a == 0.0 or mag_b == 0.0:
        return 0.0
    return dot / (mag_a * mag_b)


# ─────────────────────────── base interface ───────────────────────────────────

class EmbeddingProvider(ABC):
    """Abstract embedding provider."""

    @abstractmethod
    def embed(self, text: str) -> List[float]:
        """Embed a single text string → float list."""

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Embed multiple texts. Default: sequential calls to embed()."""
        return [self.embed(t) for t in texts]

    @property
    @abstractmethod
    def dim(self) -> int:
        """Embedding dimension."""


# ─────────────────────────── hashing provider ────────────────────────────────

class HashingEmbedder(EmbeddingProvider):
    """
    Deterministic 128-dim embedding via SHA-256 bit scatter.
    No external dependencies.  Good for unit tests and offline demos.
    """

    _DIM = 128

    @property
    def dim(self) -> int:
        return self._DIM

    def embed(self, text: str) -> List[float]:
        # We produce multiple SHA-256 digests by salting with an index
        # to fill 128 floats (each digest gives 32 bytes = 32 floats per pass,
        # so 4 passes → 128).
        raw_bytes: list[float] = []
        idx = 0
        while len(raw_bytes) < self._DIM:
            salted = f"{idx}:{text}".encode("utf-8")
            digest = hashlib.sha256(salted).digest()
            for byte in digest:
                # Center bytes around 0 so unrelated strings average ~0.0 cosine similarity
                raw_bytes.append(float(byte) - 127.5)
                if len(raw_bytes) == self._DIM:
                    break
            idx += 1

        return _l2_normalize(raw_bytes)


# ─────────────────────────── fastembed provider ───────────────────────────────

class FastEmbedEmbedder(EmbeddingProvider):
    """
    fastembed-based embedder using BAAI/bge-small-en-v1.5 (384-dim, ONNX).
    Lazy-loads the model on first use to avoid import-time overhead.
    """

    _MODEL = "BAAI/bge-small-en-v1.5"
    _DIM = 384

    def __init__(self) -> None:
        self._model = None  # lazy

    def _get_model(self):
        if self._model is None:
            try:
                from fastembed import TextEmbedding  # type: ignore
                self._model = TextEmbedding(model_name=self._MODEL)
            except ImportError as exc:
                raise RuntimeError(
                    "fastembed is not installed. "
                    "Install it with: pip install fastembed"
                ) from exc
        return self._model

    @property
    def dim(self) -> int:
        return self._DIM

    def embed(self, text: str) -> List[float]:
        model = self._get_model()
        # fastembed returns a generator of numpy arrays
        result = list(model.embed([text]))
        vec = result[0].tolist()
        return vec

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        model = self._get_model()
        return [v.tolist() for v in model.embed(texts)]


# ─────────────────────────── ollama provider ──────────────────────────────────

class OllamaEmbedder(EmbeddingProvider):
    """
    Local Ollama embedding provider (default: nomic-embed-text, 768-dim).
    Uses /api/embed (batch-capable) and falls back to /api/embeddings on older Ollama builds.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> None:
        self._base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self._model = model or settings.ollama_embed_model
        self._timeout = timeout or settings.llm_timeout
        self._dim = 768

    @property
    def dim(self) -> int:
        return self._dim

    @property
    def model_name(self) -> str:
        return self._model

    def _post_embed_batch(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(
                    f"{self._base_url}/api/embed",
                    json={"model": self._model, "input": texts},
                )
                if resp.status_code == 404:
                    # Compatibility fallback for older Ollama versions
                    vectors: List[List[float]] = []
                    for text in texts:
                        r2 = client.post(
                            f"{self._base_url}/api/embeddings",
                            json={"model": self._model, "prompt": text},
                        )
                        r2.raise_for_status()
                        emb = r2.json().get("embedding", [])
                        if not emb:
                            raise RuntimeError(f"Ollama /api/embeddings returned empty vector for model '{self._model}'")
                        vectors.append(_l2_normalize([float(v) for v in emb]))
                    self._dim = len(vectors[0])
                    return vectors

                resp.raise_for_status()
                raw_embeddings = resp.json().get("embeddings", [])
                if len(raw_embeddings) != len(texts):
                    raise RuntimeError(
                        f"Ollama /api/embed returned {len(raw_embeddings)} vectors for {len(texts)} inputs"
                    )
                vectors = [_l2_normalize([float(v) for v in emb]) for emb in raw_embeddings]
                if vectors and vectors[0]:
                    self._dim = len(vectors[0])
                return vectors
        except httpx.HTTPError as exc:
            raise RuntimeError(
                f"Ollama embedding request failed ({self._base_url}, model={self._model}): {exc}"
            ) from exc

    def embed(self, text: str) -> List[float]:
        return self._post_embed_batch([text])[0]

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        return self._post_embed_batch(texts)


# ─────────────────────────── factory ─────────────────────────────────────────

_embedder_instance: EmbeddingProvider | None = None


def reset_embedder() -> None:
    """Clear the cached embedder singleton (used when switching EMBEDDINGS in tests/evals)."""
    global _embedder_instance
    _embedder_instance = None


def get_embedder() -> EmbeddingProvider:
    """Return (and cache) the configured embedding provider."""
    global _embedder_instance
    if _embedder_instance is not None:
        return _embedder_instance

    mode = settings.embeddings
    if mode == "ollama":
        _embedder_instance = OllamaEmbedder()
    elif mode == "fastembed":
        _embedder_instance = FastEmbedEmbedder()
    else:  # default to hashing
        _embedder_instance = HashingEmbedder()

    return _embedder_instance
