"""Optional cross-encoder reranker (disabled unless RERANKER_ENABLED=true)."""

from __future__ import annotations

import threading
from functools import lru_cache

from app.core.config import get_settings


class CrossEncoderReranker:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import CrossEncoder

        self.model_name = model_name
        self._model = CrossEncoder(model_name, device="cpu")
        self._lock = threading.Lock()

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        with self._lock:
            scores = self._model.predict([(query, p) for p in passages], show_progress_bar=False)
        return [float(s) for s in scores]


@lru_cache
def get_reranker() -> CrossEncoderReranker | None:
    s = get_settings()
    return CrossEncoderReranker(s.reranker_model) if s.reranker_enabled else None
