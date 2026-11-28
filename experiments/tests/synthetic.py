"""Deterministic synthetic candidate pools for the demo dataset (stand-in for retrieval in tests).

Every answerable item gets: one chunk per gold evidence span (containing the quote), two
near-duplicate high-relevance distractors (to give redundancy something to penalize), random
distractors from the required and other documents, and a bibliography chunk.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import numpy as np

from app.optimization.base import Candidate
from experiments.lib.dataset import ResearchDataset
from experiments.lib.pools import PoolRecord, pool_hash

DEMO_DATASET = Path(__file__).resolve().parents[1] / "datasets" / "demo" / "demo-dataset.json"
NS = uuid.UUID("6f1c1d1e-0000-4000-8000-000000000000")
WORDS = [
    "signal",
    "model",
    "sensor",
    "window",
    "estimate",
    "benchmark",
    "noise",
    "baseline",
    "training",
    "gradient",
    "lattice",
    "vector",
    "threshold",
    "forecast",
    "error",
    "kalman",
    "residual",
    "gate",
    "stream",
    "drift",
    "fit",
    "sample",
    "table",
    "figure",
]


def _emb(rng: np.random.Generator, base: np.ndarray, noise: float) -> np.ndarray:
    v = base + noise * rng.standard_normal(base.shape)
    return (v / np.linalg.norm(v)).astype(np.float32)


def doc_id(doc_key: str) -> str:
    return str(uuid.uuid5(NS, f"doc:{doc_key}"))


def build_pools(ds: ResearchDataset, n_distractors: int = 10, seed: int = 7) -> list[PoolRecord]:
    rng = np.random.default_rng(seed)
    keys = [d.doc_key for d in ds.corpus]
    out = []
    for it in sorted(ds.items, key=lambda x: x.id):
        q = rng.standard_normal(16)
        q /= np.linalg.norm(q)
        cands: list[Candidate] = []

        def add(
            text: str,
            tokens: int,
            rel: float,
            doc: str,
            section: str,
            page: int,
            emb: np.ndarray,
            cands: list[Candidate] = cands,
            item_id: str = it.id,
        ) -> None:
            cid = str(uuid.uuid5(NS, f"{item_id}:{len(cands)}"))
            cands.append(
                Candidate(
                    cid,
                    text,
                    tokens,
                    round(rel, 4),
                    doc_id(doc),
                    section,
                    page,
                    page,
                    emb,
                    {"doc_key": doc, "ordinal": len(cands)},
                )
            )

        docs = it.required_documents or [keys[0]]
        for e in it.evidence:
            add(
                f"As described in the paper, {e.quote}. This is discussed further below.",
                int(rng.integers(60, 140)),
                float(rng.uniform(0.55, 0.85)),
                e.doc_key,
                e.section or "other",
                e.page or 1,
                _emb(rng, q, 0.9),
            )
        dup = _emb(rng, q, 0.3)
        dup_text = " ".join(rng.choice(WORDS, 40))
        for k in range(2):
            add(
                dup_text + (" again" if k else ""),
                150,
                0.95 - 0.01 * k,
                docs[0],
                "introduction",
                1,
                _emb(rng, dup, 0.02),
            )
        for _ in range(n_distractors):
            d = docs[int(rng.integers(0, len(docs)))] if rng.random() < 0.7 else keys[int(rng.integers(0, len(keys)))]
            add(
                " ".join(rng.choice(WORDS, int(rng.integers(20, 60)))),
                int(rng.integers(40, 220)),
                float(rng.uniform(0.2, 0.9)),
                d,
                str(rng.choice(["methods", "results", "discussion", "other"])),
                int(rng.integers(1, 10)),
                _emb(rng, q, 1.2),
            )
        add(
            "[1] A. Author. Some cited work. 2020. [2] B. Author. Another work. 2021.",
            40,
            0.6,
            docs[0],
            "references",
            12,
            _emb(rng, q, 1.5),
        )
        rec = PoolRecord(it.id, it.question, cands, [float(x) for x in q.astype(np.float32)], 12.5, 0.8)
        rec.pool_hash = pool_hash(cands)
        out.append(rec)
    return out
