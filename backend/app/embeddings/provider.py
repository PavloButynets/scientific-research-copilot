"""Embedding providers.

* ``sentence-transformers`` - real semantic embeddings (default, model is configurable).
* ``hash`` - deterministic feature-hashing embeddings. Lexical only; intended for tests
  and offline development. Any results obtained with it must be labelled as such.

Dimensionality is fixed by the database schema (EMBEDDING_DIM); a mismatching model
is rejected at load time instead of silently corrupting the vector index.
"""

from __future__ import annotations

import hashlib
import itertools
import threading
from abc import ABC, abstractmethod
from functools import lru_cache

import numpy as np
from numpy.typing import NDArray

from app.core.config import get_settings
from app.core.tokens import tokenize
from app.models.document import EMBEDDING_DIM


class EmbeddingProvider(ABC):
    name: str
    model_name: str
    dim: int

    @abstractmethod
    def embed(self, texts: list[str]) -> NDArray[np.float32]: ...

    def embed_one(self, text: str) -> NDArray[np.float32]:
        return self.embed([text])[0]


class HashEmbeddingProvider(EmbeddingProvider):
    name = "hash"

    def __init__(self, dim: int = EMBEDDING_DIM) -> None:
        self.dim = dim
        self.model_name = f"hash-{dim}"

    def embed(self, texts: list[str]) -> NDArray[np.float32]:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            toks = [t.lower() for t in tokenize(text) if t.isalnum()]
            grams = toks + [f"{a}_{b}" for a, b in itertools.pairwise(toks)]
            for g in grams:
                h = int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "little")
                out[row, h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
            norm = np.linalg.norm(out[row])
            if norm > 0:
                out[row] /= norm
        return out


class SentenceTransformerProvider(EmbeddingProvider):
    name = "sentence-transformers"

    def __init__(self, model_name: str, batch_size: int = 32) -> None:
        from sentence_transformers import SentenceTransformer  # heavy import, lazy

        self.model_name = model_name
        self.batch_size = batch_size
        self._model = SentenceTransformer(model_name, device="cpu")
        self._lock = threading.Lock()
        get_dim = getattr(self._model, "get_embedding_dimension", None) or self._model.get_sentence_embedding_dimension
        self.dim = int(get_dim() or 0)
        if self.dim != EMBEDDING_DIM:
            raise ValueError(
                f"Embedding model {model_name} has dim {self.dim}, schema expects {EMBEDDING_DIM}. "
                "Pick a matching model or create a migration for the new dimensionality."
            )

    def embed(self, texts: list[str]) -> NDArray[np.float32]:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        with self._lock:
            vecs = self._model.encode(
                texts, batch_size=self.batch_size, normalize_embeddings=True, show_progress_bar=False
            )
        return np.asarray(vecs, dtype=np.float32)


@lru_cache
def get_embedding_provider() -> EmbeddingProvider:
    s = get_settings()
    if s.embedding_provider == "hash":
        return HashEmbeddingProvider(s.embedding_dim)
    return SentenceTransformerProvider(s.embedding_model, s.embedding_batch_size)
