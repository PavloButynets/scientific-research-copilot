"""Evaluation metrics for selected contexts and generated answers.

Every metric is reported as ``{"value", "available", "reason", "kind"}`` so that
metrics which need ground truth or an external evaluator are explicitly marked
unavailable instead of being estimated or fabricated.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

import numpy as np

from app.optimization.base import Candidate
from app.optimization.similarity import similarity_matrix


def metric(value: float | None, kind: str, reason: str | None = None) -> dict[str, Any]:
    return {
        "value": None if value is None else float(value),
        "available": value is not None,
        "reason": reason,
        "kind": kind,
    }


def redundancy(selected: list[Candidate]) -> float:
    """Mean pairwise similarity among selected chunks (0 = no overlap)."""
    if len(selected) < 2:
        return 0.0
    sim = similarity_matrix(selected)
    iu = np.triu_indices(len(selected), k=1)
    return float(sim[iu].mean())


def pool_coverage(selected: list[Candidate], pool: list[Candidate]) -> float:
    """Relevance-weighted facility-location coverage of the candidate pool (unsupervised proxy)."""
    if not selected or not pool:
        return 0.0
    ids = {c.chunk_id for c in selected}
    sim = similarity_matrix(pool)
    idx = [i for i, c in enumerate(pool) if c.chunk_id in ids]
    if not idx:
        return 0.0
    r = np.array([max(0.0, c.relevance) for c in pool])
    total = r.sum() or 1.0
    return float((r * sim[idx].max(axis=0)).sum() / total)


def evidence_recall(selected_ids: list[str], relevant_ids: list[str] | None) -> float | None:
    if not relevant_ids:
        return None
    rel = set(relevant_ids)
    return len(rel & set(selected_ids)) / len(rel)


_WORD = re.compile(r"\w+")


def token_f1(prediction: str, reference: str) -> float:
    p = Counter(w.lower() for w in _WORD.findall(prediction))
    r = Counter(w.lower() for w in _WORD.findall(reference))
    common = sum((p & r).values())
    if common == 0:
        return 0.0
    precision, recall = common / sum(p.values()), common / sum(r.values())
    return 2 * precision * recall / (precision + recall)


_MARKER = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def citation_markers(answer: str) -> list[int]:
    out: list[int] = []
    for m in _MARKER.finditer(answer):
        out.extend(int(x) for x in m.group(1).split(","))
    return out


def citation_validity(answer: str, n_sources: int) -> float | None:
    markers = citation_markers(answer)
    if not markers:
        return None
    return sum(1 for m in markers if 1 <= m <= n_sources) / len(markers)


def estimated_cost_usd(input_tokens: int, output_tokens: int, in_price: float, out_price: float) -> float:
    return input_tokens / 1e6 * in_price + output_tokens / 1e6 * out_price


def context_metrics(
    *,
    selected: list[Candidate],
    pool: list[Candidate],
    budget: int,
    latency_ms: float,
    relevant_ids: list[str] | None,
    answer: str | None,
    reference_answer: str | None,
    answer_generated: bool,
    prompt_overhead_tokens: int,
    output_tokens: int | None,
    prices: tuple[float, float],
) -> dict[str, dict[str, Any]]:
    tokens = sum(c.token_count for c in selected)
    recall = evidence_recall([c.chunk_id for c in selected], relevant_ids)
    m: dict[str, dict[str, Any]] = {
        "context_tokens": metric(tokens, "measured"),
        "budget_utilization": metric(tokens / budget if budget else 0.0, "measured"),
        "chunk_count": metric(len(selected), "measured"),
        "redundancy": metric(
            redundancy(selected) if len(selected) >= 2 else None,
            "measured",
            None if len(selected) >= 2 else "undefined for fewer than 2 selected chunks",
        ),
        "pool_coverage": metric(pool_coverage(selected, pool), "proxy"),
        "evidence_recall": metric(
            recall, "ground_truth", None if recall is not None else "requires relevant_chunk_ids in the dataset"
        ),
        "latency_ms": metric(latency_ms, "measured"),
    }
    if answer_generated and answer is not None:
        m["citation_validity"] = metric(
            citation_validity(answer, len(selected)),
            "measured",
            None if citation_markers(answer) else "answer contains no citation markers",
        )
        if reference_answer:
            m["answer_token_f1"] = metric(token_f1(answer, reference_answer), "ground_truth")
        else:
            m["answer_token_f1"] = metric(None, "ground_truth", "requires reference_answer in the dataset")
        m["estimated_cost_usd"] = metric(
            estimated_cost_usd(tokens + prompt_overhead_tokens, output_tokens or 0, *prices), "estimate"
        )
    else:
        reason = "requires answer generation with a configured LLM"
        m["citation_validity"] = metric(None, "measured", reason)
        m["answer_token_f1"] = metric(None, "ground_truth", reason)
        m["estimated_cost_usd"] = metric(
            estimated_cost_usd(tokens + prompt_overhead_tokens, 0, *prices),
            "estimate",
            "input tokens only (no answer generated)",
        )
    m["faithfulness"] = metric(None, "llm_judge", "requires an external evaluator (Ragas + judge LLM), not configured")
    m["answer_correctness"] = metric(
        None, "llm_judge", "requires an external evaluator (Ragas + judge LLM) and reference answers"
    )
    return m
