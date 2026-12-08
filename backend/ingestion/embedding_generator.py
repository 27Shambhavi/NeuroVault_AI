"""Embedding generator with sentence-transformers primary and resilient fallbacks.

Primary: `sentence-transformers` (`all-MiniLM-L6-v2`, 384 dimensions).
Fallback (when PyTorch native DLLs are blocked by OS Application Control policy or
offline tests):
  1. Gemini `gemini-embedding-001` (384 dims) when explicitly enabled with a valid key.
  2. Deterministic 384-dimensional L2-normalized HashingVectorizer (word 1-2 n-grams).
"""

from __future__ import annotations

import logging
from typing import Optional

import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer

logger = logging.getLogger(__name__)


class EmbeddingGenerator:
    """Produces 384-dimensional L2-normalized embedding vectors."""

    def __init__(
        self,
        dimensions: int = 384,
        model_name: str = "all-MiniLM-L6-v2",
        prefer_sentence_transformers: bool = True,
    ) -> None:
        self.dimensions = dimensions
        self.model_name = model_name
        self.backend_name = "hashing_384"
        self._st_model = None
        self._vectorizer = HashingVectorizer(
            n_features=dimensions,
            ngram_range=(1, 2),
            alternate_sign=False,
            norm="l2",
            lowercase=True,
        )

        if prefer_sentence_transformers:
            try:
                # Fast-fail in ~0.15s if Windows App Control blocks native C extensions
                import torch._C  # noqa: F401
                import optree._C  # noqa: F401
                from sentence_transformers import SentenceTransformer

                self._st_model = SentenceTransformer(model_name)
                self.backend_name = f"sentence_transformers:{model_name}"
            except Exception as exc:
                logger.warning(
                    "sentence-transformers unavailable (%s); falling back to %s.",
                    exc,
                    self.backend_name,
                )

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts into unit-length 384-d float vectors."""
        if not texts:
            return []
        if self._st_model is not None:
            vectors = self._st_model.encode(texts, normalize_embeddings=True)
            return [vec.tolist() for vec in vectors]

        matrix = self._vectorizer.transform(texts).toarray().astype(np.float32)
        return [row.tolist() for row in matrix]

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query string."""
        return self.embed_texts([text])[0]


_DEFAULT_EMBEDDER: Optional[EmbeddingGenerator] = None


def get_embedder(dimensions: int = 384) -> EmbeddingGenerator:
    """Return a cached EmbeddingGenerator instance."""
    global _DEFAULT_EMBEDDER
    if _DEFAULT_EMBEDDER is None or _DEFAULT_EMBEDDER.dimensions != dimensions:
        _DEFAULT_EMBEDDER = EmbeddingGenerator(dimensions=dimensions)
    return _DEFAULT_EMBEDDER
