"""Research dataset schema, validation, hashing and leakage-safe dev/test splitting.

Gold evidence is annotated as *quotes on pages of documents* (not as chunk ids): chunk ids change
whenever a document is re-processed or the chunking configuration changes, quotes do not. Selected
chunks are matched to evidence spans at evaluation time (``lib/evidence.py``).
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from collections import defaultdict
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

SCHEMA_VERSION = "1.0"
_ID = r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$"


class QuestionType(StrEnum):
    DEFINITION = "definition"
    METHODOLOGY = "methodology"
    RESULTS = "results"
    NUMERICAL = "numerical"
    LIMITATIONS = "limitations"
    COMPARISON = "comparison"
    SYNTHESIS = "synthesis"
    UNANSWERABLE = "unanswerable"


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class Scope(StrEnum):
    SINGLE = "single_document"
    MULTI = "multi_document"


class Split(StrEnum):
    DEV = "dev"
    TEST = "test"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CorpusDocument(_Strict):
    """A paper of the corpus. Resolved to an ingested ``Document`` by sha256, then DOI, then exact title."""

    doc_key: str = Field(pattern=_ID)
    title: str = Field(min_length=1)
    doi: str | None = None
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    source_url: str | None = None


class EvidenceSpan(_Strict):
    id: str = Field(pattern=_ID)
    doc_key: str
    quote: str = Field(min_length=8, description="verbatim (or near-verbatim) text from the paper")
    page: int | None = Field(default=None, ge=1)
    section: str | None = None


class Claim(_Strict):
    id: str = Field(pattern=_ID)
    text: str = Field(min_length=3)
    supporting_evidence: list[str] = Field(min_length=1, description="evidence span ids; any one suffices")


class Annotation(_Strict):
    method: Literal["manual", "llm_assisted_manual_review", "synthetic"]
    annotators: list[str] = Field(min_length=1)
    reviewed: bool = False
    notes: str | None = None


class DatasetItem(_Strict):
    id: str = Field(pattern=_ID)
    split: Split
    question: str = Field(min_length=5)
    question_type: QuestionType
    difficulty: Difficulty
    scope: Scope
    answerable: bool
    required_documents: list[str] = Field(default_factory=list)
    reference_answer: str | None = None
    short_answer: str | None = Field(default=None, description="exact answer for numerical/short questions")
    evidence: list[EvidenceSpan] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    annotation: Annotation

    @model_validator(mode="after")
    def _consistent(self) -> DatasetItem:
        errors: list[str] = []
        if self.answerable:
            if not self.reference_answer:
                errors.append("answerable items need a reference_answer")
            if not self.evidence:
                errors.append("answerable items need at least one evidence span")
            if not self.claims:
                errors.append("answerable items need at least one claim")
            if self.question_type == QuestionType.UNANSWERABLE:
                errors.append("question_type 'unanswerable' requires answerable=false")
        else:
            if self.evidence or self.claims:
                errors.append("unanswerable items must not have evidence or claims")
            if self.question_type != QuestionType.UNANSWERABLE:
                errors.append("answerable=false requires question_type 'unanswerable'")
        if self.answerable:
            if self.scope == Scope.SINGLE and len(self.required_documents) != 1:
                errors.append("single_document items need exactly one required document")
            if self.scope == Scope.MULTI and len(self.required_documents) < 2:
                errors.append("multi_document items need at least two required documents")
        ev_ids = [e.id for e in self.evidence]
        if len(ev_ids) != len(set(ev_ids)):
            errors.append("evidence ids must be unique within an item")
        for e in self.evidence:
            if e.doc_key not in self.required_documents:
                errors.append(f"evidence {e.id} cites {e.doc_key}, which is not in required_documents")
        claim_ids = [c.id for c in self.claims]
        if len(claim_ids) != len(set(claim_ids)):
            errors.append("claim ids must be unique within an item")
        for c in self.claims:
            missing = sorted(set(c.supporting_evidence) - set(ev_ids))
            if missing:
                errors.append(f"claim {c.id} references unknown evidence {missing}")
        used = {e for c in self.claims for e in c.supporting_evidence}
        unused = sorted(set(ev_ids) - used)
        if unused:
            errors.append(f"evidence {unused} supports no claim")
        if errors:
            raise ValueError("; ".join(errors))
        return self


class ResearchDataset(_Strict):
    schema_version: Literal["1.0"] = "1.0"
    name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    description: str = ""
    language: str = "en"
    is_demo: bool = Field(
        default=False, description="demo/synthetic datasets can never support conclusions about the hypothesis"
    )
    corpus: list[CorpusDocument] = Field(min_length=1)
    items: list[DatasetItem] = Field(min_length=1)

    @model_validator(mode="after")
    def _cross_item(self) -> ResearchDataset:
        errors: list[str] = []
        keys = [d.doc_key for d in self.corpus]
        if len(keys) != len(set(keys)):
            errors.append("corpus doc_keys must be unique")
        known = set(keys)
        ids = [it.id for it in self.items]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            errors.append(f"duplicate item ids: {dup}")
        for it in self.items:
            unknown = sorted(set(it.required_documents) - known)
            if unknown:
                errors.append(f"item {it.id}: unknown documents {unknown}")
        by_question: dict[str, list[DatasetItem]] = defaultdict(list)
        for it in self.items:
            by_question[normalize_question(it.question)].append(it)
        for group in by_question.values():
            if len(group) > 1:
                splits = {g.split for g in group}
                kind = "leakage across dev/test" if len(splits) > 1 else "duplicate question"
                errors.append(f"{kind}: items {[g.id for g in group]} ask the same question")
        if errors:
            raise ValueError("; ".join(errors))
        return self

    def items_for(self, split: Split | str | None) -> list[DatasetItem]:
        if split in (None, "all"):
            return list(self.items)
        return [it for it in self.items if it.split == Split(split)]

    def document(self, doc_key: str) -> CorpusDocument:
        return next(d for d in self.corpus if d.doc_key == doc_key)


_WS = re.compile(r"\s+")
_WORDS = re.compile(r"[a-z0-9]+")


def normalize_question(q: str) -> str:
    return _WS.sub(" ", re.sub(r"[^\w\s]", "", q.lower())).strip()


def _jaccard(a: str, b: str) -> float:
    sa, sb = set(_WORDS.findall(a.lower())), set(_WORDS.findall(b.lower()))
    return len(sa & sb) / len(sa | sb) if sa | sb else 0.0


class DatasetError(ValueError):
    """Raised with a human-readable list of problems found in a dataset file."""


def load_dataset(path: Path) -> ResearchDataset:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DatasetError(f"dataset file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise DatasetError(f"{path}: invalid JSON at line {exc.lineno} column {exc.colno}: {exc.msg}") from exc
    try:
        return ResearchDataset.model_validate(raw)
    except ValidationError as exc:
        lines = []
        for e in exc.errors():
            loc = _describe_loc(raw, e["loc"])
            lines.append(f"  - {loc}: {e['msg'].removeprefix('Value error, ')}")
        raise DatasetError(f"{path}: {len(lines)} problem(s)\n" + "\n".join(lines)) from exc


def _describe_loc(raw: object, loc: tuple[int | str, ...]) -> str:
    """Render a pydantic location with item ids instead of bare indexes where possible."""
    parts: list[str] = []
    node = raw
    for part in loc:
        if isinstance(part, int) and isinstance(node, list) and part < len(node):
            item = node[part]
            ident = item.get("id") or item.get("doc_key") if isinstance(item, dict) else None
            parts.append(f"[{part}{f' id={ident}' if ident else ''}]")
            node = item
        else:
            parts.append(f".{part}" if parts else str(part))
            node = node.get(part) if isinstance(node, dict) else None
    return "".join(parts) or "dataset"


def dataset_hash(path: Path) -> str:
    """SHA-256 of the canonical JSON (key order and whitespace do not change the hash)."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    canonical = json.dumps(raw, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def warnings_for(ds: ResearchDataset, near_duplicate_threshold: float = 0.8) -> list[str]:
    """Non-fatal threats to validity worth reporting (near duplicates, shared documents across splits)."""
    out: list[str] = []
    items = ds.items
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            sim = _jaccard(items[i].question, items[j].question)
            if sim >= near_duplicate_threshold:
                cross = items[i].split != items[j].split
                out.append(
                    f"near-duplicate questions{' across splits' if cross else ''}: "
                    f"{items[i].id} / {items[j].id} (word Jaccard {sim:.2f})"
                )
    dev_docs = {d for it in ds.items_for(Split.DEV) for d in it.required_documents}
    test_docs = {d for it in ds.items_for(Split.TEST) for d in it.required_documents}
    shared = sorted(dev_docs & test_docs)
    if shared:
        out.append(
            f"{len(shared)} document(s) appear in both dev and test ({', '.join(shared[:10])}"
            f"{' ...' if len(shared) > 10 else ''}); tuning on dev may transfer document-specific signal"
        )
    per_doc: dict[str, int] = defaultdict(int)
    for it in ds.items:
        for d in it.required_documents:
            per_doc[d] += 1
    heavy = sorted((n, d) for d, n in per_doc.items() if n > max(5, len(ds.items) // 5))
    for n, d in heavy:
        out.append(f"document {d} is required by {n} items - results are clustered (use cluster bootstrap)")
    unreviewed = [it.id for it in ds.items if not it.annotation.reviewed]
    if unreviewed:
        out.append(
            f"{len(unreviewed)} of {len(ds.items)} items are not marked reviewed by a human annotator; "
            "results on them are pilot-grade only"
        )
    if ds.is_demo:
        out.append("dataset is marked is_demo: results cannot support conclusions about the hypothesis")
    return out


def summary(ds: ResearchDataset) -> dict[str, object]:
    def count(attr: str, items: list[DatasetItem]) -> dict[str, int]:
        c: dict[str, int] = defaultdict(int)
        for it in items:
            v = getattr(it, attr)
            c[str(v.value if hasattr(v, "value") else v)] += 1
        return dict(sorted(c.items()))

    out: dict[str, object] = {
        "name": ds.name,
        "version": ds.version,
        "is_demo": ds.is_demo,
        "documents": len(ds.corpus),
        "items": len(ds.items),
    }
    for split in (None, Split.DEV, Split.TEST):
        items = ds.items_for(split)
        out[f"by_split:{split.value if split else 'all'}"] = {
            "n": len(items),
            "question_type": count("question_type", items),
            "difficulty": count("difficulty", items),
            "scope": count("scope", items),
            "answerable": count("answerable", items),
            "annotation_method": dict(
                sorted(
                    {
                        m: sum(1 for it in items if it.annotation.method == m)
                        for m in {it.annotation.method for it in items}
                    }.items()
                )
            ),
        }
    return out


def document_clusters(items: list[DatasetItem]) -> dict[str, str]:
    """Union-find over required documents: items sharing any document end up in the same cluster.

    Returns item id -> cluster key. Unanswerable items without documents are their own cluster.
    """
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for it in items:
        docs = it.required_documents or [f"item:{it.id}"]
        for d in docs[1:]:
            ra, rb = find(docs[0]), find(d)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)
        find(docs[0])
    return {it.id: find((it.required_documents or [f"item:{it.id}"])[0]) for it in items}


def assign_splits(raw: dict, dev_ratio: float, seed: int) -> dict:
    """Assign dev/test by document cluster so no paper contributes to both splits.

    Operates on the raw JSON (items may not have a valid ``split`` yet) and returns a new dict.
    """
    if not 0 < dev_ratio < 1:
        raise ValueError("dev_ratio must be in (0, 1)")
    items = raw["items"]
    pseudo = [
        DatasetItem.model_construct(id=it["id"], required_documents=it.get("required_documents") or [])  # type: ignore[call-arg]
        for it in items
    ]
    clusters = document_clusters(pseudo)
    keys = sorted(set(clusters.values()))
    random.Random(seed).shuffle(keys)
    sizes: dict[str, int] = defaultdict(int)
    for c in clusters.values():
        sizes[c] += 1
    target = dev_ratio * len(items)
    dev_keys: set[str] = set()
    acc = 0
    for k in keys:
        if acc >= target:
            break
        dev_keys.add(k)
        acc += sizes[k]
    out = json.loads(json.dumps(raw))
    for it in out["items"]:
        it["split"] = Split.DEV.value if clusters[it["id"]] in dev_keys else Split.TEST.value
    return out


def json_schema() -> dict:
    return ResearchDataset.model_json_schema()
