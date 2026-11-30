"""Unit tests for context-selection strategies (no DB, no network)."""

import random

import numpy as np
import pytest

from app.optimization.base import (
    BudgetViolationError,
    Candidate,
    InvalidRequestError,
    OptimizationRequest,
    OptimizationResult,
    validate_result,
)
from app.optimization.registry import get_strategy, strategy_names
from app.optimization.sa_bcrag import SABCRAGStrategy
from app.optimization.similarity import normalize_scores, similarity_matrix

ALL = strategy_names()


def make_candidates(n: int = 20, seed: int = 0, dim: int = 16, with_embeddings: bool = True) -> list[Candidate]:
    rng = np.random.default_rng(seed)
    sections = ["abstract", "methods", "results", "discussion", "limitations", "references", "other"]
    out = []
    for i in range(n):
        tokens = int(rng.integers(20, 300))
        text = (
            f"Chunk {i} we evaluate the model on dataset {i % 4} achieving {rng.integers(50, 99)}% accuracy "
            + "word " * (tokens // 2)
        )
        emb = rng.normal(size=dim).astype(np.float32) if with_embeddings else None
        out.append(
            Candidate(
                chunk_id=f"c{i:03d}",
                text=text,
                token_count=tokens,
                relevance=float(rng.random()),
                document_id=f"d{i % 3}",
                section=sections[i % len(sections)],
                embedding=emb,
            )
        )
    return out


@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("budget", [0, 1, 50, 200, 750, 2000, 100_000])
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_budget_never_exceeded(name: str, budget: int, seed: int) -> None:
    req = OptimizationRequest("what are the results?", make_candidates(25, seed), budget)
    res = get_strategy(name).run(req)
    assert res.total_tokens <= budget
    assert len(set(res.selected_ids)) == len(res.selected_ids)


@pytest.mark.parametrize("name", ALL)
def test_deterministic(name: str) -> None:
    cands = make_candidates(30, seed=7)
    a = get_strategy(name).run(OptimizationRequest("limitations of the method", cands, 900))
    shuffled = cands[:]
    random.Random(3).shuffle(shuffled)
    b = get_strategy(name).run(OptimizationRequest("limitations of the method", shuffled, 900))
    assert a.selected_ids == b.selected_ids, "selection must not depend on input order"


@pytest.mark.parametrize("name", ALL)
def test_empty_candidates(name: str) -> None:
    res = get_strategy(name).run(OptimizationRequest("q", [], 1000))
    assert res.selected == []
    assert res.total_tokens == 0


@pytest.mark.parametrize("name", ALL)
def test_all_candidates_too_large(name: str) -> None:
    cands = [Candidate(f"c{i}", "x " * 500, 500, 0.9) for i in range(3)]
    res = get_strategy(name).run(OptimizationRequest("q", cands, 100))
    assert res.selected == []


@pytest.mark.parametrize("name", ALL)
def test_rejects_negative_budget(name: str) -> None:
    with pytest.raises(InvalidRequestError):
        get_strategy(name).run(OptimizationRequest("q", make_candidates(3), -1))


@pytest.mark.parametrize("name", ALL)
def test_rejects_duplicate_ids(name: str) -> None:
    c = make_candidates(2)
    with pytest.raises(InvalidRequestError):
        get_strategy(name).run(OptimizationRequest("q", [c[0], c[0]], 100))


@pytest.mark.parametrize("name", ALL)
def test_works_without_embeddings(name: str) -> None:
    res = get_strategy(name).run(OptimizationRequest("results", make_candidates(15, with_embeddings=False), 600))
    assert res.total_tokens <= 600


@pytest.mark.parametrize("name", ALL)
def test_diagnostics_consistent(name: str) -> None:
    res = get_strategy(name).run(OptimizationRequest("methods", make_candidates(20), 800))
    assert [s.chunk_id for s in res.steps] == res.selected_ids
    if res.steps:
        assert res.steps[-1].cumulative_tokens == res.total_tokens
    accounted = set(res.selected_ids) | {r.chunk_id for r in res.rejected}
    assert len(accounted) == 20


def test_validate_result_detects_violation() -> None:
    c = Candidate("a", "text", 100, 1.0)
    with pytest.raises(BudgetViolationError):
        validate_result(OptimizationResult("fake", 50, [c], [], []))


def test_top_k_truncates_prefix() -> None:
    cands = [
        Candidate("a", "a", 100, 0.9),
        Candidate("b", "b", 500, 0.8),
        Candidate("c", "c", 50, 0.7),
    ]
    res = get_strategy("top_k").run(OptimizationRequest("q", cands, 200, params={"k": 3}))
    assert res.selected_ids == ["a"]  # stops at "b", does not skip to "c"


def test_budgeted_top_k_skips_and_continues() -> None:
    cands = [
        Candidate("a", "a", 100, 0.9),
        Candidate("b", "b", 500, 0.8),
        Candidate("c", "c", 50, 0.7),
    ]
    res = get_strategy("budgeted_top_k").run(OptimizationRequest("q", cands, 200))
    assert res.selected_ids == ["a", "c"]


def test_mmr_lambda_one_equals_relevance_order() -> None:
    cands = make_candidates(15, seed=4)
    mmr = get_strategy("mmr").run(OptimizationRequest("q", cands, 10_000, params={"lambda_": 1.0}))
    btk = get_strategy("budgeted_top_k").run(OptimizationRequest("q", cands, 10_000))
    assert mmr.selected_ids == btk.selected_ids


def test_mmr_prefers_diverse_over_duplicate() -> None:
    e1 = np.array([1.0, 0.0], dtype=np.float32)
    e2 = np.array([0.0, 1.0], dtype=np.float32)
    cands = [
        Candidate("a", "a", 10, 1.0, embedding=e1),
        Candidate("a_dup", "a", 10, 0.95, embedding=e1),
        Candidate("b", "b", 10, 0.6, embedding=e2),
    ]
    res = get_strategy("mmr").run(OptimizationRequest("q", cands, 20, params={"lambda_": 0.5}))
    assert res.selected_ids == ["a", "b"]


class TestSABCRAG:
    def test_redundancy_penalty_avoids_duplicates(self) -> None:
        e1 = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        e2 = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        text = "we evaluate the method and report 92% accuracy on the dataset " * 4
        cands = [
            Candidate("a", text, 40, 1.0, section="results", embedding=e1),
            Candidate("a_dup", text, 40, 0.99, section="results", embedding=e1),
            Candidate("b", text, 40, 0.7, section="results", embedding=e2),
        ]
        res = get_strategy("sa_bcrag").run(OptimizationRequest("results", cands, 80))
        assert set(res.selected_ids) == {"a", "b"}

    def test_excludes_references_and_tiny_fragments(self) -> None:
        cands = [
            Candidate("ref", "Smith et al. 2019. Proceedings vol. 3 pp. 1-9 " * 5, 60, 1.0, section="references"),
            Candidate("tiny", "short", 3, 1.0, section="results"),
            Candidate(
                "ok", "we show significant improvement of 12.5% over the baseline " * 3, 40, 0.5, section="results"
            ),
        ]
        res = get_strategy("sa_bcrag").run(OptimizationRequest("results", cands, 1000))
        assert res.selected_ids == ["ok"]
        reasons = {r.chunk_id: r.reason for r in res.rejected}
        assert reasons == {"ref": "excluded_section", "tiny": "below_min_tokens"}

        # filters can be disabled so ablations compare on exactly the baselines' candidate pool
        res = get_strategy("sa_bcrag").run(
            OptimizationRequest("results", cands, 1000, params={"exclude_references": False, "min_tokens": 0})
        )
        assert not any(r.reason in ("excluded_section", "below_min_tokens") for r in res.rejected)
        assert "ref" not in {r.chunk_id for r in res.rejected if r.reason == "excluded_section"}

    def test_section_awareness_shifts_selection(self) -> None:
        text = "the procedure is described and the findings are reported in detail " * 3
        cands = [
            Candidate("m", text, 50, 0.8, section="methods"),
            Candidate("l", text + " limitation", 50, 0.8, section="limitations"),
        ]
        strat = get_strategy("sa_bcrag")
        params = {"gamma": 3.0, "use_best_singleton": False}
        lim = strat.run(OptimizationRequest("what are the limitations?", cands, 50, params=params))
        met = strat.run(OptimizationRequest("which method and architecture is used?", cands, 50, params=params))
        assert lim.selected_ids == ["l"]
        assert met.selected_ids == ["m"]

    def test_objective_matches_marginal_gains(self) -> None:
        strat = SABCRAGStrategy()
        cands = make_candidates(12, seed=11)
        res = strat.run(
            OptimizationRequest(
                "results of the evaluation", cands, 700, params={"use_best_singleton": False, "min_tokens": 0}
            )
        )
        total_gain = sum(s.marginal_gain for s in res.steps)
        assert res.objective_value == pytest.approx(total_gain, rel=1e-6, abs=1e-6)

    def test_zero_lambda_no_nan(self) -> None:
        res = get_strategy("sa_bcrag").run(OptimizationRequest("q", make_candidates(10), 500, params={"lambda_": 0.0}))
        assert all(np.isfinite(s.marginal_gain) for s in res.steps)

    def test_unknown_params_ignored(self) -> None:
        res = get_strategy("sa_bcrag").run(OptimizationRequest("q", make_candidates(5), 500, params={"bogus": 1}))
        assert "bogus" not in res.params


def test_similarity_matrix_properties() -> None:
    sim = similarity_matrix(make_candidates(8))
    assert sim.shape == (8, 8)
    assert np.allclose(np.diag(sim), 1.0)
    assert np.allclose(sim, sim.T)
    assert sim.min() >= 0.0 and sim.max() <= 1.0


def test_normalize_scores() -> None:
    assert normalize_scores([]) == []
    assert normalize_scores([2.0, 2.0]) == [1.0, 1.0]
    assert normalize_scores([0.0, 5.0, 10.0]) == [0.0, 0.5, 1.0]


class TestSABCRAGv2:
    def test_fills_budget_that_v1_leaves_unused(self):
        cands = make_candidates(30, seed=4)
        params = {"lambda_": 3.0, "redundancy_threshold": 0.0}  # v1 stops early under a heavy penalty
        v1 = get_strategy("sa_bcrag").run(OptimizationRequest("results", cands, 2000, params=params))
        v2 = get_strategy("sa_bcrag_v2").run(
            OptimizationRequest("results", cands, 2000, params=params | {"cost_exponent": 1.0, "relevance_floor": 0})
        )
        assert v2.total_tokens > v1.total_tokens
        assert set(v1.selected_ids) <= set(v2.selected_ids)
        assert any("budget fill" in n for n in v2.notes)

    def test_fill_disabled_and_floor_zero_equals_v1(self):
        cands = make_candidates(25, seed=5)
        same = {"cost_exponent": 1.0, "relevance_floor": 0.0, "fill_budget": False}
        v1 = get_strategy("sa_bcrag").run(OptimizationRequest("methods", cands, 900))
        v2 = get_strategy("sa_bcrag_v2").run(OptimizationRequest("methods", cands, 900, params=same))
        assert v1.selected_ids == v2.selected_ids

    def test_relevance_floor_excludes_weak_candidates(self):
        cands = make_candidates(25, seed=6)
        res = get_strategy("sa_bcrag_v2").run(OptimizationRequest("q", cands, 100_000, params={"relevance_floor": 0.5}))
        best = max(c.relevance for c in cands)
        assert all(c.relevance >= 0.5 * best for c in res.selected)
        assert any(r.reason == "below_relevance_floor" for r in res.rejected)

    def test_fill_skips_near_duplicates(self):
        base = make_candidates(6, seed=7)
        dup = Candidate(
            "dup",
            base[0].text,
            base[0].token_count,
            base[0].relevance - 1e-6,
            base[0].document_id,
            base[0].section,
            embedding=base[0].embedding,
        )
        res = get_strategy("sa_bcrag_v2").run(
            OptimizationRequest(
                "q",
                [*base, dup],
                100_000,
                params={"relevance_floor": 0.0, "min_tokens": 0, "exclude_references": False, "lambda_": 5.0},
            )
        )
        # the greedy step rejects the duplicate via the penalty; the fill step must not add it back
        assert not ({base[0].chunk_id, "dup"} <= set(res.selected_ids))
        assert len(res.selected_ids) == len(base)
