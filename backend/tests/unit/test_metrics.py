from app.evaluation.metrics import citation_markers, citation_validity, context_metrics, token_f1
from app.optimization.base import Candidate


def test_citation_markers_and_validity() -> None:
    ans = "A [1]. B [2, 3]. C [7]."
    assert citation_markers(ans) == [1, 2, 3, 7]
    assert citation_validity(ans, 3) == 0.75
    assert citation_validity("no cites", 3) is None


def test_token_f1() -> None:
    assert token_f1("the cat sat", "the cat sat") == 1.0
    assert token_f1("dog", "cat") == 0.0


def test_unavailable_metrics_are_marked() -> None:
    sel = [Candidate("a", "alpha beta", 10, 1.0)]
    m = context_metrics(
        selected=sel,
        pool=sel,
        budget=100,
        latency_ms=1.0,
        relevant_ids=None,
        answer=None,
        reference_answer=None,
        answer_generated=False,
        prompt_overhead_tokens=50,
        output_tokens=None,
        prices=(4.0, 20.0),
    )
    assert m["context_tokens"]["value"] == 10
    assert m["redundancy"]["available"] is False  # single chunk -> undefined, not "0 = perfect"
    for name in ("evidence_recall", "answer_token_f1", "faithfulness", "answer_correctness", "citation_validity"):
        assert m[name]["available"] is False and m[name]["value"] is None and m[name]["reason"]
