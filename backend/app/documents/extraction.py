"""PDF text extraction with page metadata and best-effort section identification (PyMuPDF)."""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass

import pymupdf as fitz

from app.optimization.sections import Section, classify_heading


class PDFExtractionError(Exception):
    pass


@dataclass
class TextLine:
    page: int  # 1-based
    text: str
    size: float
    bold: bool


@dataclass
class Segment:
    """A run of body text on one page belonging to one section."""

    page: int
    section: str
    section_title: str | None
    text: str


@dataclass
class ExtractedDocument:
    page_count: int
    segments: list[Segment]
    title: str | None
    metadata: dict


_WS = re.compile(r"[ \t\u00a0]+")
_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
# NUL and other C0 control characters (except \t \n) break PostgreSQL text columns.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean_text(text: str) -> str:
    return _CONTROL.sub(" ", text)


def _join_spans(spans: list[dict]) -> str:
    """Join spans, inserting a space where there is a visible horizontal gap.

    Some PDF producers position words individually without space glyphs; naive
    concatenation would merge them ("FLAREisapplicable...").
    """
    parts: list[str] = []
    prev_x1: float | None = None
    for s in spans:
        txt = s.get("text", "")
        x0, x1 = s.get("bbox", (0, 0, 0, 0))[0], s.get("bbox", (0, 0, 0, 0))[2]
        gap_threshold = 0.15 * float(s.get("size", 10.0))
        gap = parts and prev_x1 is not None and x0 - prev_x1 > gap_threshold
        if gap and not parts[-1].endswith(" ") and not txt.startswith(" "):
            parts.append(" ")
        parts.append(txt)
        prev_x1 = x1
    return "".join(parts)


def _iter_lines(doc: fitz.Document) -> list[TextLine]:
    lines: list[TextLine] = []
    for pno, page in enumerate(doc, start=1):
        data = page.get_text("dict", sort=True)
        for block in data.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
                if not spans:
                    continue
                text = _WS.sub(" ", clean_text(_join_spans(spans))).strip()
                size = max(s.get("size", 0.0) for s in spans)
                bold = all((s.get("flags", 0) & 16) or "bold" in s.get("font", "").lower() for s in spans)
                lines.append(TextLine(pno, text, size, bool(bold)))
    return lines


def _is_heading(line: TextLine, body_size: float) -> Section | None:
    words = line.text.split()
    if not words or len(words) > 10 or line.text.endswith((",", ";")):
        return None
    section = classify_heading(line.text)
    if section is None:
        return None
    emphasized = line.bold or line.size >= body_size * 1.08 or line.text.isupper()
    # Exact short headings ("Results") are accepted even without typographic emphasis.
    return section if emphasized or len(words) <= 3 else None


def extract_pdf(data: bytes) -> ExtractedDocument:
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # PyMuPDF raises various exception types
        raise PDFExtractionError(f"Cannot open PDF: {exc}") from exc
    try:
        if doc.needs_pass:
            raise PDFExtractionError("PDF is password protected")
        lines = _iter_lines(doc)
        if not lines:
            raise PDFExtractionError("No extractable text found (the PDF may be scanned; OCR is not supported yet)")
        body_size = statistics.median(line.size for line in lines)
        segments: list[Segment] = []
        section, title = Section.OTHER.value, None
        buf: list[str] = []
        buf_page = lines[0].page
        seen_first_heading = False

        def flush() -> None:
            text = _HYPHEN_BREAK.sub(r"\1\2", "\n".join(buf)).replace("\n", " ").strip()
            if text:
                segments.append(Segment(buf_page, section, title, _WS.sub(" ", text)))
            buf.clear()

        for line in lines:
            heading = _is_heading(line, body_size)
            if heading is not None:
                flush()
                section, title = heading.value, line.text
                buf_page = line.page
                seen_first_heading = True
                continue
            if line.page != buf_page:
                flush()
                buf_page = line.page
            buf.append(line.text)
        flush()
        if not seen_first_heading:
            for s in segments:
                s.section = Section.OTHER.value
        meta = doc.metadata or {}
        return ExtractedDocument(
            page_count=doc.page_count,
            segments=segments,
            title=(meta.get("title") or None),
            metadata={k: v for k, v in meta.items() if v},
        )
    finally:
        doc.close()
