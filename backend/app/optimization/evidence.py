"""Heuristic, deterministic evidence-quality score for a chunk, in [0, 1].

Signals favoured: quantitative/statistical statements, explicit methodological
claims, in-text citations and adequate length. Penalised: bibliography-like
fragments and very short fragments. This is an interpretable prior, not a learned
model; its usefulness is an empirical question for the evaluation lab.
"""

from __future__ import annotations

import re

_NUMBER = re.compile(r"\b\d+(\.\d+)?\s*%|\b\d+\.\d+\b|\b\d{2,}\b")
_STAT = re.compile(
    r"\b(p\s*[<=>]\s*0?\.\d+|confidence interval|95%\s*ci|std|standard deviation|"
    r"significant(ly)?|f1|accuracy|precision|recall|auc|bleu|rouge|rmse|mae|"
    r"baseline|outperform\w*|improv\w*|ablation)\b",
    re.IGNORECASE,
)
_METHOD = re.compile(
    r"\b(we (propose|present|introduce|evaluate|train|use|conduct|measure|find|show|observe)|"
    r"our (method|approach|model|results|experiments)|dataset|experiment\w*|participants|sample)\b",
    re.IGNORECASE,
)
_CITATION = re.compile(r"\[\d+(?:[,\u2013\-]\s*\d+)*\]|\([A-Z][A-Za-z\-]+(?: et al\.)?,? \d{4}\)")
_REFERENCE_LIKE = re.compile(r"(et al\.|doi:|arxiv|proceedings|vol\.|pp\.|\b(19|20)\d{2}\b)", re.IGNORECASE)


def evidence_quality(text: str, token_count: int) -> float:
    numbers = len(_NUMBER.findall(text))
    stats = len(_STAT.findall(text))
    methods = len(_METHOD.findall(text))
    cites = len(_CITATION.findall(text))
    refs = len(_REFERENCE_LIKE.findall(text))

    score = 0.0
    score += min(0.25, 0.05 * numbers)
    score += min(0.20, 0.07 * stats)
    score += min(0.20, 0.07 * methods)
    score += min(0.05, 0.025 * cites)
    # length adequacy: full credit between 60 and 600 tokens
    if token_count >= 60:
        score += 0.30 if token_count <= 600 else 0.15
    else:
        score += 0.30 * token_count / 60.0
    # bibliography-like density penalty
    words = max(1, len(text.split()))
    if refs / words > 0.06:
        score -= 0.5
    return float(min(1.0, max(0.0, score)))
