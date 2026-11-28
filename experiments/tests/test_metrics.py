import pytest

from app.optimization.base import Candidate
from experiments.lib.dataset import Annotation, Claim, DatasetItem, EvidenceSpan
from experiments.lib.metrics import MatchConfig, answer_metrics, chunk_supports, context_metrics

ANN = Annotation(method="synthetic", annotators=["t"])
CFG = MatchConfig()


def item(answerable=True, short=None):
    if not answerable:
        return DatasetItem(
            id="u",
            split="test",
            question="Unknown thing?",
            question_type="unanswerable",
            difficulty="easy",
            scope="single_document",
            answerable=False,
            required_documents=["a"],
            annotation=ANN,
        )
    return DatasetItem(
        id="q",
        split="test",
        question="What was measured?",
        question_type="results",
        difficulty="easy",
        scope="multi_document",
        answerable=True,
        required_documents=["a", "b"],
        reference_answer="Accuracy was 91.4 percent and latency dropped by half.",
        short_answer=short,
        evidence=[
            EvidenceSpan(id="e1", doc_key="a", quote="accuracy reached 91.4 percent on the benchmark", page=3),
            EvidenceSpan(id="e2", doc_key="b", quote="latency dropped by half compared to the baseline", page=5),
        ],
        claims=[
            Claim(id="c1", text="accuracy 91.4", supporting_evidence=["e1"]),
            Claim(id="c2", text="latency halved", supporting_evidence=["e2"]),
        ],
        annotation=ANN,
    )


def cand(cid, text, doc="a", page=3, tokens=100, rel=0.5, section="results"):
    return Candidate(cid, text, tokens, rel, f"doc-{doc}", section, page, page, None, {"doc_key": doc})


GOOD_A = cand("ga", "In our experiments accuracy reached 91.4 percent on the benchmark set.")
GOOD_B = cand("gb", "Moreover latency dropped by half compared to the baseline system.", doc="b", page=5)
NOISE = cand("n1", "Unrelated discussion of hardware and datasets.", page=9)


def test_chunk_supports_requires_doc_and_page():
    span = item().evidence[0]
    assert chunk_supports(GOOD_A, span, CFG)
    assert not chunk_supports(cand("x", GOOD_A.text, doc="b"), span, CFG)
    assert not chunk_supports(cand("x", GOOD_A.text, page=7), span, CFG)
    assert chunk_supports(cand("x", GOOD_A.text, page=4), span, MatchConfig(page_tolerance=1))
    assert not chunk_supports(cand("x", "accuracy on the benchmark"), span, CFG)  # too little of the quote


def test_context_metrics_values():
    m = context_metrics(item(), [GOOD_A, NOISE], [GOOD_A, GOOD_B, NOISE], 400, 1.5, CFG)
    v = {k: x.value for k, x in m.items()}
    assert v["evidence_recall"] == 0.5
    assert v["claim_coverage"] == 0.5
    assert v["context_precision"] == 0.5
    assert v["document_recall"] == 0.5
    assert v["pool_evidence_recall"] == 1.0
    assert v["context_tokens"] == 200 and v["budget_utilization"] == 0.5
    assert v["utility_per_token"] == 0.5
    assert v["evidence_recall_per_1k_tokens"] == pytest.approx(2.5)
    assert v["unique_documents"] == 1


def test_identical_fragments_are_fully_redundant():
    m = context_metrics(item(), [GOOD_A, cand("dup", GOOD_A.text)], [GOOD_A], 400, 0, CFG)
    assert m["redundancy"].value == pytest.approx(1.0)


def test_empty_selection_and_single_chunk():
    m = context_metrics(item(), [], [GOOD_A], 400, 0, CFG)
    assert m["evidence_recall"].value == 0.0
    assert not m["context_precision"].available and m["context_precision"].reason
    assert not m["redundancy"].available
    assert m["budget_utilization"].value == 0


def test_unanswerable_has_no_gold_metrics():
    m = context_metrics(item(False), [NOISE], [NOISE], 400, 0, CFG)
    assert not m["evidence_recall"].available
    assert "unanswerable" in m["evidence_recall"].reason
    assert m["redundancy"].available is False and m["context_tokens"].value == 100


def test_answer_metrics_citations():
    ctx = [GOOD_A, NOISE, GOOD_B]
    a = answer_metrics(item(short="91.4"), "Accuracy was 91.4% [1] and latency fell [3] [7].", ctx, CFG)
    v = {k: x.value for k, x in a.items()}
    assert v["abstained"] == 0 and v["abstention_correct"] == 1
    assert v["citation_validity"] == pytest.approx(2 / 3)
    assert v["invalid_citation_rate"] == pytest.approx(1 / 3)
    assert v["citation_precision"] == 1.0
    assert v["citation_recall"] == 1.0
    assert v["exact_match"] == 1.0
    assert v["cited_document_correctness"] == 1.0


def test_answer_metrics_wrong_citation_and_abstention():
    v = {k: x.value for k, x in answer_metrics(item(), "Accuracy was high [2].", [GOOD_A, NOISE], CFG).items()}
    assert v["citation_precision"] == 0.0 and v["citation_recall"] == 0.0
    ab = answer_metrics(item(), "INSUFFICIENT_EVIDENCE\nnothing", [GOOD_A], CFG)
    assert ab["abstained"].value == 1 and ab["abstention_correct"].value == 0
    un = answer_metrics(item(False), "INSUFFICIENT_EVIDENCE", [NOISE], CFG)
    assert un["abstention_correct"].value == 1 and not un["citation_precision"].available


def test_answer_missing_because_of_llm_error():
    a = answer_metrics(item(), None, [GOOD_A], CFG, error="TimeoutError: boom")
    assert all(not x.available for x in a.values())
    assert "TimeoutError" in a["abstained"].reason
