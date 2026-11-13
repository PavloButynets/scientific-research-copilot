"""Baseline 1 - naive Top-K.

Takes the K most relevant chunks, then truncates to the longest relevance-ordered
prefix that fits into the budget (the behaviour of a typical RAG pipeline that
retrieves K chunks and cuts the prompt when it overflows).
"""

from typing import Any

from app.optimization.base import (
    Candidate,
    ContextStrategy,
    OptimizationRequest,
    OptimizationResult,
    RejectedCandidate,
    SelectionStep,
    relevance_order,
)


class TopKStrategy(ContextStrategy):
    name = "top_k"
    label = "Top-K"
    description = "K most relevant chunks, truncated to the longest prefix that fits the budget."
    default_params = {"k": 5}
    param_specs = [{"name": "k", "type": "int", "min": 1, "max": 50, "description": "Chunks to take"}]

    def _select(self, request: OptimizationRequest, params: dict[str, Any]) -> OptimizationResult:
        k = max(1, int(params["k"]))
        ordered = relevance_order(request.candidates)
        selected: list[Candidate] = []
        steps: list[SelectionStep] = []
        rejected: list[RejectedCandidate] = []
        used = 0
        truncated = False
        for rank, c in enumerate(ordered):
            if rank >= k:
                rejected.append(RejectedCandidate(c.chunk_id, "not_in_top_k"))
                continue
            if truncated or used + c.token_count > request.budget:
                truncated = True
                rejected.append(RejectedCandidate(c.chunk_id, "over_budget"))
                continue
            used += c.token_count
            selected.append(c)
            steps.append(
                SelectionStep(
                    step=len(steps) + 1,
                    chunk_id=c.chunk_id,
                    token_count=c.token_count,
                    cumulative_tokens=used,
                    marginal_gain=c.relevance,
                    gain_per_token=c.relevance / max(c.token_count, 1),
                    components={"relevance": c.relevance},
                )
            )
        notes = ["prefix truncated by budget"] if truncated else []
        return OptimizationResult(self.name, request.budget, selected, steps, rejected, notes=notes)
