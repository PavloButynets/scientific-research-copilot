"""Baseline 2 - Budgeted Top-K (greedy knapsack fill by relevance).

Walks candidates in relevance order and adds every chunk that still fits,
skipping (not stopping at) chunks that would overflow the budget.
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


class BudgetedTopKStrategy(ContextStrategy):
    name = "budgeted_top_k"
    label = "Budgeted Top-K"
    description = "Adds chunks in relevance order, skipping any that would exceed the token budget."
    default_params = {"min_relevance": 0.0}
    param_specs = [
        {
            "name": "min_relevance",
            "type": "float",
            "min": 0.0,
            "max": 1.0,
            "step": 0.05,
            "description": "Ignore candidates below this normalized relevance",
        }
    ]

    def _select(self, request: OptimizationRequest, params: dict[str, Any]) -> OptimizationResult:
        min_rel = float(params["min_relevance"])
        selected: list[Candidate] = []
        steps: list[SelectionStep] = []
        rejected: list[RejectedCandidate] = []
        used = 0
        for c in relevance_order(request.candidates):
            if c.relevance < min_rel:
                rejected.append(RejectedCandidate(c.chunk_id, "below_min_relevance"))
                continue
            if used + c.token_count > request.budget:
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
        return OptimizationResult(self.name, request.budget, selected, steps, rejected)
