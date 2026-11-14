from app.optimization.evidence import evidence_quality
from app.optimization.sections import (
    QueryIntent,
    Section,
    classify_heading,
    detect_intents,
    section_weights_for_query,
)


def test_classify_heading_variants() -> None:
    assert classify_heading("1. Introduction") == Section.INTRODUCTION
    assert classify_heading("3.2 Experimental Setup") == Section.METHODS
    assert classify_heading("RESULTS") == Section.RESULTS
    assert classify_heading("V. Limitations and Future Work") == Section.LIMITATIONS
    assert classify_heading("References") == Section.REFERENCES
    assert classify_heading("Abstract") == Section.ABSTRACT
    assert classify_heading("The cat sat on the mat and did many other things for a while") is None


def test_detect_intents() -> None:
    assert QueryIntent.LIMITATIONS in detect_intents("What are the limitations of this study?")
    assert detect_intents("hello") == {QueryIntent.GENERAL: 1.0}


def test_section_weights_sum_and_references_zero() -> None:
    w = section_weights_for_query("compare the results")
    assert w["references"] == 0.0
    assert all(0.0 <= v <= 1.0 for v in w.values())


def test_evidence_quality_ranges() -> None:
    strong = (
        "We evaluate our method on three datasets and observe a significant improvement of 12.4% "
        "accuracy over the baseline (p < 0.01), with F1 = 0.87 [12]. " * 3
    )
    weak = "This is nice."
    refs = "Smith J, et al. (2019). Proceedings of ACL, vol. 3, pp. 1-9. doi:10.1/abc. " * 5
    assert evidence_quality(strong, 120) > evidence_quality(weak, 4)
    assert evidence_quality(refs, 120) < evidence_quality(strong, 120)
    for t in (strong, weak, refs):
        assert 0.0 <= evidence_quality(t, 100) <= 1.0
