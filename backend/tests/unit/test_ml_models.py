"""Smoke tests for the real embedding model and cross-encoder reranker.

Experiments must use the real sentence-transformers model (the ``hash`` provider is for tests
only), so we check that it loads with the schema's dimensionality and ranks semantically.
Skipped when the ``ml`` extra is not installed or the model is not in the local HF cache
(tests never download models).
"""

from __future__ import annotations

import os

import numpy as np
import pytest

from app.core.config import get_settings

pytestmark = pytest.mark.ml

pytest.importorskip("sentence_transformers")


def _cached(model: str) -> bool:
    from huggingface_hub import try_to_load_from_cache

    return isinstance(try_to_load_from_cache(model, "config.json"), str)


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")


def test_sentence_transformer_embeddings() -> None:
    from app.embeddings.provider import EMBEDDING_DIM, SentenceTransformerProvider

    model = get_settings().embedding_model
    if not _cached(model):
        pytest.skip(f"{model} not in the local Hugging Face cache")
    p = SentenceTransformerProvider(model, batch_size=4)
    assert p.dim == EMBEDDING_DIM
    assert p.embed([]).shape == (0, EMBEDDING_DIM)
    v = p.embed(
        [
            "Retrieval-augmented generation selects evidence passages for a language model.",
            "RAG retrieves supporting documents before the model writes an answer.",
            "The recipe needs two eggs and a cup of flour.",
        ]
    )
    assert v.shape == (3, EMBEDDING_DIM) and v.dtype == np.float32
    assert np.allclose(np.linalg.norm(v, axis=1), 1.0, atol=1e-4)
    assert float(v[0] @ v[1]) > float(v[0] @ v[2]) + 0.2


def test_cross_encoder_reranker() -> None:
    from app.embeddings.reranker import CrossEncoderReranker

    model = get_settings().reranker_model
    if not _cached(model):
        pytest.skip(f"{model} not in the local Hugging Face cache")
    r = CrossEncoderReranker(model)
    assert r.score("q", []) == []
    s = r.score(
        "How is the context budget enforced?",
        ["The optimizer never exceeds the token budget of the context.", "Bananas are yellow."],
    )
    assert s[0] > s[1]


def test_reranker_disabled_by_default() -> None:
    from app.embeddings.reranker import get_reranker

    if os.environ.get("RERANKER_ENABLED", "false") == "false":
        get_reranker.cache_clear()
        assert get_reranker() is None
