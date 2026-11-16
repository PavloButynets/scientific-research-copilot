"""Section-aware chunking with configurable token size and overlap.

Chunks never cross section boundaries (so each chunk carries one section label)
and record the page span they were drawn from.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.tokens import count_tokens
from app.documents.extraction import Segment

_SENT_SPLIT = re.compile(r"(?<=[\.\?\!])\s+(?=[A-Z0-9\(\[])")


@dataclass
class Chunk:
    ordinal: int
    text: str
    token_count: int
    page_start: int
    page_end: int
    section: str
    section_title: str | None


@dataclass
class _Unit:
    text: str
    tokens: int
    page: int


def _units(segment: Segment, max_tokens: int) -> list[_Unit]:
    out: list[_Unit] = []
    for sent in _SENT_SPLIT.split(segment.text):
        sent = sent.strip()
        if not sent:
            continue
        n = count_tokens(sent)
        if n <= max_tokens:
            out.append(_Unit(sent, n, segment.page))
            continue
        # very long "sentence" (tables, run-on text): split on words
        words, cur = sent.split(), []
        for w in words:
            cur.append(w)
            if count_tokens(" ".join(cur)) >= max_tokens:
                out.append(_Unit(" ".join(cur), count_tokens(" ".join(cur)), segment.page))
                cur = []
        if cur:
            out.append(_Unit(" ".join(cur), count_tokens(" ".join(cur)), segment.page))
    return out


def chunk_segments(segments: list[Segment], chunk_size: int = 350, overlap: int = 60) -> list[Chunk]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if not 0 <= overlap < chunk_size:
        raise ValueError("overlap must be in [0, chunk_size)")

    # group consecutive segments by section (keeps page info per unit)
    groups: list[tuple[str, str | None, list[_Unit]]] = []
    for seg in segments:
        units = _units(seg, chunk_size)
        if groups and groups[-1][0] == seg.section and groups[-1][1] == seg.section_title:
            groups[-1][2].extend(units)
        else:
            groups.append((seg.section, seg.section_title, units))

    chunks: list[Chunk] = []
    for section, title, units in groups:
        i = 0
        while i < len(units):
            window: list[_Unit] = []
            tokens = 0
            j = i
            while j < len(units) and (not window or tokens + units[j].tokens <= chunk_size):
                window.append(units[j])
                tokens += units[j].tokens
                j += 1
            text = " ".join(u.text for u in window)
            chunks.append(
                Chunk(
                    ordinal=len(chunks),
                    text=text,
                    token_count=count_tokens(text),
                    page_start=min(u.page for u in window),
                    page_end=max(u.page for u in window),
                    section=section,
                    section_title=title,
                )
            )
            if j >= len(units):
                break
            # step back to create the overlap, always making forward progress
            back, k = 0, j
            while k - 1 > i and back + units[k - 1].tokens <= overlap:
                k -= 1
                back += units[k].tokens
            i = k
    return chunks
