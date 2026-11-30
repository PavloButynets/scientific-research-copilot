"""SA-BCRAG v2 - revision of SA-BCRAG after the diagnostic experiment (experimental).

The v1 evaluation (dev split, ablations) showed two failure modes:

1. dividing the marginal gain by the full token cost (rho = 1) favours short, weakly relevant
   fragments over complete evidence paragraphs;
2. the redundancy penalty drives marginal gains to <= 0 early, so the greedy stops with much of the
   budget unused (about 1.9k of 4k tokens) and does not improve with larger budgets.

v2 keeps the v1 objective and greedy unchanged and adds three controls:

* ``cost_exponent`` (rho) is a tunable parameter with a lower default (gain / t^rho);
* ``relevance_floor``: candidates with relevance < floor * max relevance in the pool are not
  considered, so structural priors cannot pull in clearly off-topic fragments;
* ``fill_budget``: after the greedy stops, the remaining budget is filled in relevance order with
  candidates that are not near-duplicates (similarity < ``duplicate_threshold``) of anything selected.

The defaults below were chosen on the dev split only with a rule fixed before the grid was run
(``experiments/configs/v2-tuning-dev.json``: highest mean dev evidence recall over budgets 512-4096):
cost_exponent = 0 (no per-token division), relevance_floor = 0.3, lambda = 0.8 (v1 value).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from app.optimization.base import (
    Candidate,
    OptimizationRequest,
    OptimizationResult,
    RejectedCandidate,
    SelectionStep,
    relevance_order,
)
from app.optimization.sa_bcrag import SABCRAGStrategy
from app.optimization.sections import Section
from app.optimization.similarity import similarity_matrix


class SABCRAGv2Strategy(SABCRAGStrategy):
    name = "sa_bcrag_v2"
    label = "SA-BCRAG v2 (experimental)"
    description = (
        "SA-BCRAG with tunable cost normalisation, a relative relevance floor and budget filling "
        "with non-duplicate fragments after the greedy stops."
    )
    default_params = {
        **SABCRAGStrategy.default_params,
        "cost_exponent": 0.0,
        "relevance_floor": 0.3,
        "fill_budget": True,
        "duplicate_threshold": 0.9,
    }
    param_specs = [
        *[s for s in SABCRAGStrategy.param_specs if s["name"] != "cost_exponent"],
        {
            "name": "cost_exponent",
            "type": "float",
            "min": 0,
            "max": 1,
            "step": 0.05,
            "description": "rho in gain / tokens^rho (1 = per token, 0 = ignore cost)",
        },
        {
            "name": "relevance_floor",
            "type": "float",
            "min": 0,
            "max": 1,
            "step": 0.05,
            "description": "Ignore candidates below this fraction of the pool's best relevance",
        },
        {"name": "fill_budget", "type": "bool", "description": "Fill leftover budget in relevance order"},
        {
            "name": "duplicate_threshold",
            "type": "float",
            "min": 0.5,
            "max": 1,
            "step": 0.01,
            "description": "Fill step skips fragments at least this similar to a selected one",
        },
    ]

    def _select(self, request: OptimizationRequest, params: dict[str, Any]) -> OptimizationResult:
        floor = float(params["relevance_floor"])
        cands = list(request.candidates)
        r_max = max((float(np.clip(c.relevance, 0.0, 1.0)) for c in cands), default=0.0)
        kept = [c for c in cands if float(np.clip(c.relevance, 0.0, 1.0)) >= floor * r_max]
        low = [RejectedCandidate(c.chunk_id, "below_relevance_floor") for c in cands if c not in kept]

        base = super()._select(
            OptimizationRequest(request.query, kept, request.budget, request.query_embedding, params), params
        )
        selected = list(base.selected)
        steps = list(base.steps)
        notes = [n for n in base.notes if not n.startswith("components:")]

        if params["fill_budget"]:
            pool = self._pool(kept, params)
            if pool:
                sim = similarity_matrix(pool)
                pos = {c.chunk_id: i for i, c in enumerate(pool)}
                chosen = [pos[c.chunk_id] for c in selected]
                used = sum(c.token_count for c in selected)
                dup = float(params["duplicate_threshold"])
                added = 0
                for i, c in enumerate(pool):  # pool is in relevance order
                    if i in chosen or used + c.token_count > request.budget:
                        continue
                    if chosen and float(sim[i, chosen].max()) >= dup:
                        continue
                    chosen.append(i)
                    selected.append(c)
                    used += c.token_count
                    added += 1
                    steps.append(
                        SelectionStep(
                            step=len(steps) + 1,
                            chunk_id=c.chunk_id,
                            token_count=c.token_count,
                            cumulative_tokens=used,
                            marginal_gain=0.0,
                            gain_per_token=0.0,
                            components={"fill_relevance": float(c.relevance)},
                        )
                    )
                if added:
                    notes.append(f"budget fill added {added} fragment(s)")

        chosen_ids = {c.chunk_id for c in selected}
        used_tokens = sum(c.token_count for c in selected)
        rejected = low + [
            r
            if r.reason in ("below_min_tokens", "excluded_section")
            else RejectedCandidate(
                r.chunk_id,
                "over_budget"
                if used_tokens + next(c.token_count for c in kept if c.chunk_id == r.chunk_id) > request.budget
                else "not_selected",
            )
            for r in base.rejected
            if r.chunk_id not in chosen_ids
        ]

        pool = self._pool(kept, params)
        objective_value = base.objective_value
        if pool:
            feats = self._features(request, pool)
            sim = similarity_matrix(pool)
            pos = {c.chunk_id: i for i, c in enumerate(pool)}
            final = self.objective([pos[c.chunk_id] for c in selected], feats, sim, params)
            objective_value = float(final["objective"])
            notes.append("components: " + ", ".join(f"{k}={v:.3f}" for k, v in final.items() if k != "objective"))
        return OptimizationResult(
            strategy=self.name,
            budget=request.budget,
            selected=selected,
            steps=steps,
            rejected=rejected,
            objective_value=objective_value,
            notes=notes,
        )

    @staticmethod
    def _pool(cands: list[Candidate], params: dict[str, Any]) -> list[Candidate]:
        """The same pre-filter v1 applies, in relevance order."""
        return [
            c
            for c in relevance_order(cands)
            if c.token_count >= int(params["min_tokens"])
            and not (params["exclude_references"] and c.section == Section.REFERENCES.value)
        ]
