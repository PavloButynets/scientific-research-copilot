"""Baseline 3 - Maximal Marginal Relevance (Carbonell & Goldstein, 1998) under a budget.

score(i | S) = lambda * rel(i) - (1 - lambda) * max_{j in S} sim(i, j)

The highest-scoring chunk that still fits the budget is added at each step.
"""

from typing import Any

import numpy as np

from app.optimization.base import (
    Candidate,
    ContextStrategy,
    OptimizationRequest,
    OptimizationResult,
    RejectedCandidate,
    SelectionStep,
    relevance_order,
)
from app.optimization.similarity import similarity_matrix


class MMRStrategy(ContextStrategy):
    name = "mmr"
    label = "MMR"
    description = "Maximal Marginal Relevance: trades relevance against similarity to already-selected chunks."
    default_params = {"lambda_": 0.7}
    param_specs = [
        {
            "name": "lambda_",
            "type": "float",
            "min": 0.0,
            "max": 1.0,
            "step": 0.05,
            "description": "1.0 = pure relevance, 0.0 = pure diversity",
        }
    ]

    def _select(self, request: OptimizationRequest, params: dict[str, Any]) -> OptimizationResult:
        lam = float(params["lambda_"])
        cands = relevance_order(request.candidates)
        n = len(cands)
        sim = similarity_matrix(cands)
        remaining = list(range(n))
        max_sim = np.zeros(n)
        selected: list[Candidate] = []
        steps: list[SelectionStep] = []
        rejected: list[RejectedCandidate] = []
        used = 0
        while remaining:
            feasible = [i for i in remaining if used + cands[i].token_count <= request.budget]
            if not feasible:
                break
            # deterministic: ties resolved by relevance order index (lower index first)
            best = max(feasible, key=lambda i: (lam * cands[i].relevance - (1 - lam) * max_sim[i], -i))
            c = cands[best]
            score = lam * c.relevance - (1 - lam) * max_sim[best]
            used += c.token_count
            selected.append(c)
            steps.append(
                SelectionStep(
                    step=len(steps) + 1,
                    chunk_id=c.chunk_id,
                    token_count=c.token_count,
                    cumulative_tokens=used,
                    marginal_gain=float(score),
                    gain_per_token=float(score) / max(c.token_count, 1),
                    components={"relevance": c.relevance, "max_similarity": float(max_sim[best])},
                )
            )
            remaining.remove(best)
            max_sim = np.maximum(max_sim, sim[best])
        for i in remaining:
            rejected.append(RejectedCandidate(cands[i].chunk_id, "over_budget"))
        return OptimizationResult(self.name, request.budget, selected, steps, rejected)
