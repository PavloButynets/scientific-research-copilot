"""Scientific document structure: section taxonomy, query intent and section weights."""

from __future__ import annotations

import re
from enum import StrEnum


class Section(StrEnum):
    ABSTRACT = "abstract"
    INTRODUCTION = "introduction"
    RELATED_WORK = "related_work"
    METHODS = "methods"
    RESULTS = "results"
    DISCUSSION = "discussion"
    LIMITATIONS = "limitations"
    CONCLUSION = "conclusion"
    REFERENCES = "references"
    OTHER = "other"


# Ordered: first matching pattern wins. Patterns match a heading line (numbering stripped).
_SECTION_PATTERNS: list[tuple[Section, re.Pattern[str]]] = [
    (Section.ABSTRACT, re.compile(r"^(abstract|summary)$")),
    (Section.REFERENCES, re.compile(r"^(references|bibliography|works cited|literature cited)$")),
    (Section.LIMITATIONS, re.compile(r"^(limitations?|threats to validity|limitations and future work)")),
    (Section.RELATED_WORK, re.compile(r"^(related work|background|literature review|prior work|state of the art)")),
    (Section.INTRODUCTION, re.compile(r"^(introduction|motivation)")),
    (
        Section.METHODS,
        re.compile(
            r"^(methods?|methodology|materials and methods|approach|proposed (method|approach|model)|"
            r"model|experimental (setup|design)|experiments?|implementation|system design|data(set)?s?)"
        ),
    ),
    (Section.RESULTS, re.compile(r"^(results?|evaluation|findings|experimental results|performance)")),
    (Section.DISCUSSION, re.compile(r"^(discussion|analysis|ablation)")),
    (Section.CONCLUSION, re.compile(r"^(conclusions?|concluding remarks|future work|summary and conclusions?)")),
]

_NUMBERING = re.compile(r"^\s*((\d+(\.\d+)*)|[ivxlc]+|[a-z])[\.\)]?\s+", re.IGNORECASE)


def normalize_heading(heading: str) -> str:
    h = _NUMBERING.sub("", heading.strip()).strip().lower()
    return re.sub(r"[:\.\s]+$", "", h)


def classify_heading(heading: str) -> Section | None:
    h = normalize_heading(heading)
    if not h or len(h) > 80:
        return None
    for section, pattern in _SECTION_PATTERNS:
        if pattern.search(h):
            return section
    return None


class QueryIntent(StrEnum):
    METHODOLOGY = "methodology"
    RESULTS = "results"
    LIMITATIONS = "limitations"
    COMPARISON = "comparison"
    BACKGROUND = "background"
    GENERAL = "general"


_INTENT_KEYWORDS: dict[QueryIntent, tuple[str, ...]] = {
    QueryIntent.LIMITATIONS: (
        "limitation",
        "weakness",
        "drawback",
        "shortcoming",
        "threat",
        "bias",
        "fail",
        "caveat",
        "future work",
        "open problem",
    ),
    QueryIntent.METHODOLOGY: (
        "method",
        "approach",
        "how do",
        "how does",
        "how did",
        "architecture",
        "algorithm",
        "procedure",
        "dataset",
        "trained",
        "training",
        "setup",
        "design",
        "implement",
        "model",
    ),
    QueryIntent.RESULTS: (
        "result",
        "finding",
        "performance",
        "accuracy",
        "outperform",
        "improve",
        "effect",
        "score",
        "metric",
        "evaluation",
        "achieve",
        "significant",
        "how well",
    ),
    QueryIntent.COMPARISON: (
        "compare",
        "comparison",
        "versus",
        " vs",
        "differ",
        "difference",
        "contrast",
        "better than",
    ),
    QueryIntent.BACKGROUND: ("what is", "define", "definition", "background", "motivation", "overview", "why"),
}

# Intent -> section prior weights in [0, 1]. References are never useful as evidence.
SECTION_WEIGHTS: dict[QueryIntent, dict[Section, float]] = {
    QueryIntent.METHODOLOGY: {
        Section.METHODS: 1.0,
        Section.ABSTRACT: 0.6,
        Section.INTRODUCTION: 0.4,
        Section.RESULTS: 0.4,
        Section.DISCUSSION: 0.3,
        Section.RELATED_WORK: 0.3,
        Section.LIMITATIONS: 0.3,
        Section.CONCLUSION: 0.3,
        Section.OTHER: 0.3,
        Section.REFERENCES: 0.0,
    },
    QueryIntent.RESULTS: {
        Section.RESULTS: 1.0,
        Section.DISCUSSION: 0.7,
        Section.ABSTRACT: 0.7,
        Section.CONCLUSION: 0.6,
        Section.METHODS: 0.3,
        Section.INTRODUCTION: 0.3,
        Section.LIMITATIONS: 0.3,
        Section.RELATED_WORK: 0.2,
        Section.OTHER: 0.3,
        Section.REFERENCES: 0.0,
    },
    QueryIntent.LIMITATIONS: {
        Section.LIMITATIONS: 1.0,
        Section.DISCUSSION: 0.8,
        Section.CONCLUSION: 0.6,
        Section.RESULTS: 0.4,
        Section.METHODS: 0.3,
        Section.ABSTRACT: 0.3,
        Section.INTRODUCTION: 0.2,
        Section.RELATED_WORK: 0.2,
        Section.OTHER: 0.3,
        Section.REFERENCES: 0.0,
    },
    QueryIntent.COMPARISON: {
        Section.RESULTS: 0.9,
        Section.RELATED_WORK: 0.8,
        Section.DISCUSSION: 0.8,
        Section.METHODS: 0.6,
        Section.ABSTRACT: 0.6,
        Section.CONCLUSION: 0.5,
        Section.INTRODUCTION: 0.4,
        Section.LIMITATIONS: 0.4,
        Section.OTHER: 0.3,
        Section.REFERENCES: 0.0,
    },
    QueryIntent.BACKGROUND: {
        Section.INTRODUCTION: 1.0,
        Section.ABSTRACT: 0.9,
        Section.RELATED_WORK: 0.8,
        Section.CONCLUSION: 0.5,
        Section.METHODS: 0.4,
        Section.DISCUSSION: 0.4,
        Section.RESULTS: 0.3,
        Section.LIMITATIONS: 0.2,
        Section.OTHER: 0.3,
        Section.REFERENCES: 0.0,
    },
    QueryIntent.GENERAL: {
        Section.ABSTRACT: 0.8,
        Section.RESULTS: 0.7,
        Section.CONCLUSION: 0.7,
        Section.METHODS: 0.6,
        Section.DISCUSSION: 0.6,
        Section.INTRODUCTION: 0.5,
        Section.LIMITATIONS: 0.5,
        Section.RELATED_WORK: 0.4,
        Section.OTHER: 0.4,
        Section.REFERENCES: 0.0,
    },
}


def detect_intents(query: str) -> dict[QueryIntent, float]:
    """Soft intent distribution from keyword matches; GENERAL when nothing matches."""
    q = f" {query.lower()} "
    hits = {intent: sum(1 for kw in kws if kw in q) for intent, kws in _INTENT_KEYWORDS.items()}
    total = sum(hits.values())
    if total == 0:
        return {QueryIntent.GENERAL: 1.0}
    return {intent: n / total for intent, n in hits.items() if n > 0}


def section_weights_for_query(query: str) -> dict[str, float]:
    """Mixture of per-intent section priors, weighted by the soft intent distribution."""
    intents = detect_intents(query)
    weights: dict[str, float] = {}
    for section in Section:
        weights[section.value] = sum(p * SECTION_WEIGHTS[i][section] for i, p in intents.items())
    return weights
