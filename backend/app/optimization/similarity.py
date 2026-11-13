"""Similarity utilities shared by MMR, SA-BCRAG and evaluation metrics."""

from __future__ import annotations

import re

import numpy as np
from numpy.typing import NDArray

from app.optimization.base import Candidate

_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "with",
        "we",
        "our",
        "which",
        "these",
        "those",
        "can",
        "using",
        "used",
        "use",
        "than",
        "also",
        "into",
    ]
)


def content_terms(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 2}


def _jaccard_matrix(texts: list[str]) -> NDArray[np.float64]:
    sets = [content_terms(t) for t in texts]
    n = len(sets)
    m = np.eye(n, dtype=np.float64)
    for i in range(n):
        for j in range(i + 1, n):
            union = len(sets[i] | sets[j])
            v = len(sets[i] & sets[j]) / union if union else 0.0
            m[i, j] = m[j, i] = v
    return m


def similarity_matrix(candidates: list[Candidate]) -> NDArray[np.float64]:
    """Pairwise cosine similarity clipped to [0, 1].

    Falls back to lexical Jaccard similarity when any candidate lacks an embedding,
    so the strategies remain usable (and testable) without an embedding model.
    """
    n = len(candidates)
    if n == 0:
        return np.zeros((0, 0))
    if all(c.embedding is not None for c in candidates):
        mat = np.vstack([np.asarray(c.embedding, dtype=np.float64) for c in candidates])
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        mat = mat / norms
        sim = np.clip(mat @ mat.T, 0.0, 1.0)
        np.fill_diagonal(sim, 1.0)
        return sim
    return _jaccard_matrix([c.text for c in candidates])


def normalize_scores(scores: list[float]) -> list[float]:
    """Min-max normalization into [0, 1]; constant inputs map to 1.0."""
    if not scores:
        return []
    lo, hi = min(scores), max(scores)
    if hi - lo < 1e-12:
        return [1.0 for _ in scores]
    return [(s - lo) / (hi - lo) for s in scores]
