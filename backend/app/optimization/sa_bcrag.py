"""SA-BCRAG - Scientific-Aware Budget-Constrained RAG context selection (experimental).

Objective for a selected set S (all terms computed over the candidate pool V):

    F(S) = alpha * R(S) + beta * Q(S) + gamma * A(S) + delta * C(S) - lambda * D(S)

    R(S) = sum_{i in S} r_i                         relevance (normalized retrieval score)
    Q(S) = sum_{i in S} q_i                         evidence quality prior (evidence.py)
    A(S) = sum_{i in S} w(sec_i | query)            query-aware section prior (sections.py)
    C(S) = sum_{j in V} r_j * max_{i in S} s_ij / sum_{j in V} r_j
                                                    relevance-weighted facility-location coverage
    D(S) = sum_{i<j in S} max(0, s_ij - tau) / (1 - tau)
                                                    pairwise redundancy above threshold tau

subject to  sum_{i in S} t_i <= B.

R, Q, A are modular; C is monotone submodular; -D is submodular (D is supermodular),
so F is submodular but not necessarily monotone. We use the cost-benefit greedy:

    i* = argmax_{i feasible} [F(S + i) - F(S)] / t_i^rho

stopping when no feasible candidate has a positive marginal gain, and then return the
better of the greedy set and the best feasible singleton (Khuller et al., 1999; Lin &
Bilmes, 2010). For monotone submodular F this "modified greedy" carries a constant-
factor approximation guarantee; with the redundancy penalty the guarantee does not
formally hold and the method should be treated as a heuristic whose value must be
established experimentally.
"""

from __future__ import annotations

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
from app.optimization.evidence import evidence_quality
from app.optimization.sections import Section, section_weights_for_query
from app.optimization.similarity import similarity_matrix


class SABCRAGStrategy(ContextStrategy):
    name = "sa_bcrag"
    label = "SA-BCRAG (experimental)"
    description = (
        "Greedy marginal-utility-per-token selection over relevance, evidence quality, "
        "query-aware section priors and coverage, penalising redundancy."
    )
    default_params = {
        "alpha": 1.0,
        "beta": 0.3,
        "gamma": 0.4,
        "delta": 1.0,
        "lambda_": 0.8,
        "redundancy_threshold": 0.35,
        "cost_exponent": 1.0,
        "min_tokens": 15,
        "exclude_references": True,
        "use_best_singleton": True,
    }
    param_specs = [
        {"name": "alpha", "type": "float", "min": 0, "max": 3, "step": 0.1, "description": "Relevance weight"},
        {"name": "beta", "type": "float", "min": 0, "max": 3, "step": 0.1, "description": "Evidence-quality weight"},
        {"name": "gamma", "type": "float", "min": 0, "max": 3, "step": 0.1, "description": "Section-awareness weight"},
        {"name": "delta", "type": "float", "min": 0, "max": 3, "step": 0.1, "description": "Coverage weight"},
        {"name": "lambda_", "type": "float", "min": 0, "max": 3, "step": 0.1, "description": "Redundancy penalty"},
        {
            "name": "redundancy_threshold",
            "type": "float",
            "min": 0,
            "max": 0.95,
            "step": 0.05,
            "description": "Similarity above which pairs count as redundant",
        },
        {
            "name": "cost_exponent",
            "type": "float",
            "min": 0,
            "max": 1,
            "step": 0.1,
            "description": "rho in gain / tokens^rho (1 = per token, 0 = ignore cost)",
        },
        {"name": "min_tokens", "type": "int", "min": 0, "max": 200, "description": "Drop fragments shorter than this"},
        {
            "name": "exclude_references",
            "type": "bool",
            "description": "Drop bibliography fragments (disable to compare on exactly the baselines' pool)",
        },
        {"name": "use_best_singleton", "type": "bool", "description": "Compare with the best single chunk"},
    ]

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _features(request: OptimizationRequest, cands: list[Candidate]) -> dict[str, np.ndarray]:
        sec_w = section_weights_for_query(request.query)
        r = np.array([float(np.clip(c.relevance, 0.0, 1.0)) for c in cands])
        q = np.array([evidence_quality(c.text, c.token_count) for c in cands])
        a = np.array([sec_w.get(c.section or Section.OTHER.value, sec_w[Section.OTHER.value]) for c in cands])
        t = np.array([max(1, c.token_count) for c in cands], dtype=np.float64)
        return {"r": r, "q": q, "a": a, "t": t}

    def objective(
        self, idx: list[int], feats: dict[str, np.ndarray], sim: np.ndarray, p: dict[str, Any]
    ) -> dict[str, float]:
        """Evaluate F and its components for an index set (used for diagnostics and tests)."""
        r, q, a = feats["r"], feats["q"], feats["a"]
        tau = float(p["redundancy_threshold"])
        if not idx:
            comps = {"relevance": 0.0, "evidence": 0.0, "section": 0.0, "coverage": 0.0, "redundancy": 0.0}
        else:
            sub = sim[np.ix_(idx, idx)]
            iu = np.triu_indices(len(idx), k=1)
            red = float(np.sum(np.maximum(0.0, sub[iu] - tau)) / (1.0 - tau)) if len(idx) > 1 else 0.0
            wsum = float(r.sum()) or 1.0
            cov = float(np.sum(r * sim[idx].max(axis=0)) / wsum)
            comps = {
                "relevance": float(r[idx].sum()),
                "evidence": float(q[idx].sum()),
                "section": float(a[idx].sum()),
                "coverage": cov,
                "redundancy": red,
            }
        comps["objective"] = (
            p["alpha"] * comps["relevance"]
            + p["beta"] * comps["evidence"]
            + p["gamma"] * comps["section"]
            + p["delta"] * comps["coverage"]
            - p["lambda_"] * comps["redundancy"]
        )
        return comps

    # ------------------------------------------------------------------ main
    def _select(self, request: OptimizationRequest, params: dict[str, Any]) -> OptimizationResult:
        budget = request.budget
        rejected: list[RejectedCandidate] = []
        min_tokens = int(params["min_tokens"])
        pool: list[Candidate] = []
        for c in relevance_order(request.candidates):
            if c.token_count < min_tokens:
                rejected.append(RejectedCandidate(c.chunk_id, "below_min_tokens"))
            elif params["exclude_references"] and c.section == Section.REFERENCES.value:
                rejected.append(RejectedCandidate(c.chunk_id, "excluded_section"))
            else:
                pool.append(c)
        if not pool:
            return OptimizationResult(self.name, budget, [], [], rejected, objective_value=0.0)

        feats = self._features(request, pool)
        sim = similarity_matrix(pool)
        r, q, a, t = feats["r"], feats["q"], feats["a"], feats["t"]
        alpha, beta, gamma, delta, lam = (float(params[k]) for k in ("alpha", "beta", "gamma", "delta", "lambda_"))
        tau = float(params["redundancy_threshold"])
        rho = float(params["cost_exponent"])
        n = len(pool)
        tok = np.array([c.token_count for c in pool], dtype=np.int64)
        wsum = float(r.sum()) or 1.0
        modular = alpha * r + beta * q + gamma * a

        selected: list[int] = []
        in_s = np.zeros(n, dtype=bool)
        best_cover = np.zeros(n)  # max_{i in S} s_ij for each j
        red_acc = np.zeros(n)  # sum_{j in S} max(0, s_ij - tau)/(1 - tau) for each i
        used = 0
        steps: list[SelectionStep] = []

        while True:
            feasible = (~in_s) & (tok + used <= budget)
            if not feasible.any():
                break
            cover_gain = (np.maximum(sim, best_cover[None, :]) - best_cover[None, :]) @ r / wsum
            gains = modular + delta * cover_gain - lam * red_acc
            ratio = gains / np.power(t, rho)
            ratio[~feasible] = -np.inf
            # deterministic argmax: highest ratio; ties -> lower index (relevance order)
            best = int(np.argmax(ratio))
            if gains[best] <= 0 or not np.isfinite(ratio[best]):
                break
            selected.append(best)
            in_s[best] = True
            used += int(tok[best])
            steps.append(
                SelectionStep(
                    step=len(steps) + 1,
                    chunk_id=pool[best].chunk_id,
                    token_count=pool[best].token_count,
                    cumulative_tokens=used,
                    marginal_gain=float(gains[best]),
                    gain_per_token=float(ratio[best]),
                    components={
                        "relevance": float(alpha * r[best]),
                        "evidence": float(beta * q[best]),
                        "section": float(gamma * a[best]),
                        "coverage": float(delta * cover_gain[best]),
                        "redundancy": float(-lam * red_acc[best]),
                    },
                )
            )
            best_cover = np.maximum(best_cover, sim[best])
            red_acc += np.maximum(0.0, sim[best] - tau) / (1.0 - tau)

        greedy_obj = self.objective(selected, feats, sim, params)["objective"]
        notes: list[str] = []
        if params["use_best_singleton"]:
            singles = [
                (self.objective([i], feats, sim, params)["objective"], -i)
                for i in range(n)
                if pool[i].token_count <= budget
            ]
            if singles:
                s_obj, neg_i = max(singles)
                if s_obj > greedy_obj + 1e-12:
                    i = -neg_i
                    notes.append("best singleton outperformed greedy set")
                    selected = [i]
                    greedy_obj = s_obj
                    steps = [
                        SelectionStep(
                            1,
                            pool[i].chunk_id,
                            pool[i].token_count,
                            pool[i].token_count,
                            s_obj,
                            s_obj / float(t[i]) ** rho,
                            {"objective": s_obj},
                        )
                    ]

        chosen = set(selected)
        used_tokens = sum(pool[i].token_count for i in selected)
        for i in range(n):
            if i in chosen:
                continue
            reason = "over_budget" if used_tokens + pool[i].token_count > budget else "non_positive_gain"
            rejected.append(RejectedCandidate(pool[i].chunk_id, reason))

        final = self.objective(selected, feats, sim, params)
        notes.append("components: " + ", ".join(f"{k}={v:.3f}" for k, v in final.items() if k != "objective"))
        return OptimizationResult(
            strategy=self.name,
            budget=budget,
            selected=[pool[i] for i in selected],
            steps=steps,
            rejected=rejected,
            objective_value=float(final["objective"]),
            notes=notes,
        )
