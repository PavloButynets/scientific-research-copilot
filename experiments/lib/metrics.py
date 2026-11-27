"""Context-, answer- and citation-level metrics against quote-level gold evidence.

Matching rule (``chunk_supports``): a chunk *supports* an evidence span when it comes from the
span's document, its page range contains the span's page (if annotated, ± ``page_tolerance``) and at
least ``containment`` of the quote's content terms occur in the chunk. Content terms are lower-cased
alphanumeric words longer than two characters, minus stop words (``app.optimization.similarity``).

Every metric value is a ``Metric``: ``value=None`` means *not available* (with a reason), never 0.
Formulas are documented in docs/experiment-protocol.md (section "Metrics").
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.evaluation.metrics import citation_markers, token_f1
from app.optimization.base import Candidate
from app.optimization.similarity import content_terms, similarity_matrix
from app.rag.prompt import INSUFFICIENT
from experiments.lib.dataset import DatasetItem, EvidenceSpan


@dataclass(frozen=True)
class Metric:
    value: float | None
    reason: str | None = None

    @property
    def available(self) -> bool:
        return self.value is not None

    def as_dict(self) -> dict[str, Any]:
        return {"value": self.value, "available": self.available, "reason": self.reason}


def m(value: float | None, reason: str | None = None) -> Metric:
    return Metric(None if value is None else float(value), None if value is not None else reason)


@dataclass(frozen=True)
class MatchConfig:
    containment: float = 0.6
    page_tolerance: int = 0


# ----------------------------------------------------------------------------- matching
def doc_key_of(c: Candidate) -> str | None:
    return c.metadata.get("doc_key")


def chunk_supports(c: Candidate, span: EvidenceSpan, cfg: MatchConfig) -> bool:
    if doc_key_of(c) != span.doc_key:
        return False
    if span.page is not None and c.page_start is not None:
        lo = c.page_start - cfg.page_tolerance
        hi = (c.page_end if c.page_end is not None else c.page_start) + cfg.page_tolerance
        if not lo <= span.page <= hi:
            return False
    q_terms = content_terms(span.quote)
    if not q_terms:  # quote made only of short/stop words: fall back to normalized substring
        return _norm(span.quote) in _norm(c.text)
    return len(q_terms & content_terms(c.text)) / len(q_terms) >= cfg.containment


_SPACE = re.compile(r"\s+")


def _norm(s: str) -> str:
    return _SPACE.sub(" ", s.lower()).strip()


def support_map(chunks: Sequence[Candidate], item: DatasetItem, cfg: MatchConfig) -> dict[str, set[str]]:
    """chunk id -> ids of the gold evidence spans it supports."""
    return {c.chunk_id: {e.id for e in item.evidence if chunk_supports(c, e, cfg)} for c in chunks}


def covered_spans(selected: Iterable[Candidate], smap: dict[str, set[str]]) -> set[str]:
    out: set[str] = set()
    for c in selected:
        out |= smap.get(c.chunk_id, set())
    return out


def covered_claims(item: DatasetItem, spans: set[str]) -> set[str]:
    return {cl.id for cl in item.claims if spans & set(cl.supporting_evidence)}


# ----------------------------------------------------------------------------- context level
def context_metrics(
    item: DatasetItem,
    selected: list[Candidate],
    pool: list[Candidate],
    budget: int,
    optimizer_ms: float,
    cfg: MatchConfig,
) -> dict[str, Metric]:
    """Metrics of one selected context. Gold-based metrics are unavailable for unanswerable items."""
    tokens = sum(c.token_count for c in selected)
    out: dict[str, Metric] = {
        "context_tokens": m(tokens),
        "budget_utilization": m(tokens / budget if budget > 0 else None, "budget is 0"),
        "chunk_count": m(len(selected)),
        "unique_documents": m(len({c.document_id for c in selected})),
        "unique_sections": m(len({c.section or "other" for c in selected})),
        "mean_relevance": m(float(np.mean([c.relevance for c in selected])) if selected else None, "no chunk selected"),
        "redundancy": m(_redundancy(selected), "undefined for fewer than 2 selected chunks"),
        "optimizer_ms": m(optimizer_ms),
    }
    gold = [
        "context_precision",
        "evidence_recall",
        "context_recall",
        "claim_coverage",
        "document_recall",
        "utility_per_token",
        "evidence_recall_per_1k_tokens",
        "pool_evidence_recall",
    ]
    if not item.answerable:
        out.update({k: m(None, "unanswerable item (no gold evidence)") for k in gold})
        return out

    smap = support_map(pool, item, cfg)
    pool_spans = covered_spans(pool, smap)
    spans = covered_spans(selected, smap)
    supporting = [c for c in selected if smap.get(c.chunk_id)]
    n_ev = len(item.evidence)
    recall = len(spans) / n_ev
    out["pool_evidence_recall"] = m(len(pool_spans) / n_ev)
    out["evidence_recall"] = m(recall)
    out["context_precision"] = m(len(supporting) / len(selected) if selected else None, "no chunk selected")
    out["context_recall"] = m(_term_recall(item.evidence, selected))
    out["claim_coverage"] = m(len(covered_claims(item, spans)) / len(item.claims))
    req = set(item.required_documents)
    out["document_recall"] = m(len(req & {doc_key_of(c) for c in selected}) / len(req))
    out["utility_per_token"] = m(sum(c.token_count for c in supporting) / tokens if tokens else None, "empty context")
    out["evidence_recall_per_1k_tokens"] = m(recall / (tokens / 1000) if tokens else None, "empty context")
    return out


def _redundancy(selected: list[Candidate]) -> float | None:
    if len(selected) < 2:
        return None
    sim = similarity_matrix(selected)
    iu = np.triu_indices(len(selected), k=1)
    return float(sim[iu].mean())


def _term_recall(evidence: list[EvidenceSpan], selected: list[Candidate]) -> float:
    """Share of gold-quote content terms present in the selected context (soft, order-free)."""
    gold: set[str] = set()
    for e in evidence:
        gold |= {f"{e.doc_key}:{t}" for t in content_terms(e.quote)}
    if not gold:
        return 0.0
    have: set[str] = set()
    for c in selected:
        have |= {f"{doc_key_of(c)}:{t}" for t in content_terms(c.text)}
    return len(gold & have) / len(gold)


# ----------------------------------------------------------------------------- answer level
def is_abstention(answer: str) -> bool:
    return answer.strip().startswith(INSUFFICIENT)


_NUM = re.compile(r"-?\d+(?:[.,]\d+)?")


def exact_match(answer: str, short_answer: str) -> bool:
    """Normalized containment of the short gold answer; numbers compared numerically."""
    gold_nums = [x.replace(",", ".") for x in _NUM.findall(short_answer)]
    if gold_nums:
        ans_nums = {x.replace(",", ".") for x in _NUM.findall(answer)}
        return all(any(_num_eq(g, a) for a in ans_nums) for g in gold_nums)
    return _norm(short_answer) in _norm(answer)


def _num_eq(a: str, b: str) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-9
    except ValueError:
        return a == b


def answer_metrics(
    item: DatasetItem,
    answer: str | None,
    context: list[Candidate],
    cfg: MatchConfig,
    error: str | None = None,
) -> dict[str, Metric]:
    """Deterministic answer and citation metrics (no LLM judge).

    ``context`` is the list of sources in prompt order: marker [n] refers to ``context[n-1]``.
    """
    names = [
        "abstained",
        "abstention_correct",
        "exact_match",
        "answer_token_f1",
        "citation_validity",
        "invalid_citation_rate",
        "citation_precision",
        "citation_recall",
        "cited_document_correctness",
        "cited_page_correctness",
        "has_citation",
    ]
    if answer is None:
        reason = f"no answer ({error})" if error else "answer generation not run"
        return {k: m(None, reason) for k in names}

    abstained = is_abstention(answer) or not context
    out: dict[str, Metric] = {
        "abstained": m(float(abstained)),
        "abstention_correct": m(float(abstained == (not item.answerable))),
    }
    if item.short_answer and item.answerable:
        out["exact_match"] = m(float(not abstained and exact_match(answer, item.short_answer)))
    else:
        out["exact_match"] = m(None, "no short_answer annotated")
    out["answer_token_f1"] = (
        m(token_f1(answer, item.reference_answer))
        if item.reference_answer and not abstained
        else m(None, "abstained or no reference answer")
    )

    markers = citation_markers(answer)
    valid = [k for k in markers if 1 <= k <= len(context)]
    out["has_citation"] = m(float(bool(markers)))
    if not markers:
        none = "answer contains no citation markers"
        for k in (
            "citation_validity",
            "invalid_citation_rate",
            "citation_precision",
            "citation_recall",
            "cited_document_correctness",
            "cited_page_correctness",
        ):
            out[k] = m(None, none)
        if item.answerable and not abstained:
            out["citation_recall"] = m(0.0)  # claims exist, none are cited
        return out
    out["citation_validity"] = m(len(valid) / len(markers))
    out["invalid_citation_rate"] = m(1 - len(valid) / len(markers))
    if not item.answerable:
        for k in ("citation_precision", "citation_recall", "cited_document_correctness", "cited_page_correctness"):
            out[k] = m(None, "unanswerable item (no gold evidence)")
        return out
    cited = [context[k - 1] for k in sorted(set(valid))]
    if not cited:
        for k in ("citation_precision", "citation_recall", "cited_document_correctness", "cited_page_correctness"):
            out[k] = m(None, "no valid citation markers")
        return out
    smap = support_map(cited, item, cfg)
    out["citation_precision"] = m(sum(1 for c in cited if smap[c.chunk_id]) / len(cited))
    out["citation_recall"] = m(len(covered_claims(item, covered_spans(cited, smap))) / len(item.claims))
    req = set(item.required_documents)
    out["cited_document_correctness"] = m(sum(1 for c in cited if doc_key_of(c) in req) / len(cited))
    paged = [e for e in item.evidence if e.page is not None]
    if paged:
        ok = 0
        for c in cited:
            lo, hi = c.page_start, c.page_end if c.page_end is not None else c.page_start
            ok += any(
                e.doc_key == doc_key_of(c) and lo is not None and hi is not None and lo <= e.page <= hi
                for e in paged
                if e.page is not None
            )
        out["cited_page_correctness"] = m(ok / len(cited))
    else:
        out["cited_page_correctness"] = m(None, "no page-annotated evidence")
    return out
