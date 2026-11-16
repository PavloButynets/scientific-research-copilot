import pytest

from app.documents.chunking import chunk_segments
from app.documents.extraction import PDFExtractionError, Segment, extract_pdf
from app.documents.storage import is_pdf
from tests.pdf_factory import make_pdf


def test_extract_sections_and_pages() -> None:
    doc = extract_pdf(make_pdf())
    assert doc.page_count >= 1
    sections = {s.section for s in doc.segments}
    assert {"abstract", "introduction", "methods", "results", "limitations", "references"} <= sections
    assert all(s.page >= 1 for s in doc.segments)


def test_extract_rejects_garbage() -> None:
    with pytest.raises(PDFExtractionError):
        extract_pdf(b"not a pdf at all")


def test_is_pdf() -> None:
    assert is_pdf(make_pdf())
    assert not is_pdf(b"<html>")


def test_chunking_respects_size_overlap_and_sections() -> None:
    segs = [
        Segment(1, "methods", "Methods", "Sentence number one is here. " * 40),
        Segment(2, "methods", "Methods", "Another sentence follows now. " * 40),
        Segment(2, "results", "Results", "Result sentence with 50% gain. " * 10),
    ]
    chunks = chunk_segments(segs, chunk_size=80, overlap=15)
    assert chunks, "expected chunks"
    assert all(c.token_count <= 80 for c in chunks)
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))
    assert {c.section for c in chunks} == {"methods", "results"}
    assert any(c.page_start == 1 and c.page_end == 2 for c in chunks), "chunk spanning pages expected"
    # chunks never mix sections
    for c in chunks:
        if c.section == "results":
            assert "Result sentence" in c.text and "Another sentence" not in c.text


def test_chunking_validates_arguments() -> None:
    with pytest.raises(ValueError):
        chunk_segments([], chunk_size=0)
    with pytest.raises(ValueError):
        chunk_segments([], chunk_size=10, overlap=10)


def test_clean_text_removes_control_characters() -> None:
    from app.documents.extraction import clean_text

    assert clean_text("a\x00b\x07c\td\ne") == "a b c\td\ne"
