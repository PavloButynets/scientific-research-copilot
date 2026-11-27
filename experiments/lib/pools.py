"""Frozen candidate pools: retrieval is executed once per question and persisted.

Every arm and budget then selects from the *same* serialized pool (verified by ``pool_hash``), so
differences between arms are attributable to context selection only, and experiments can be re-run
offline without the database.

Retrieval scope is the whole corpus of the dataset (all resolved documents), never the item's
``required_documents`` - restricting retrieval to the gold documents would leak annotation into the
system under test.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.optimization.base import Candidate
from experiments.lib.dataset import DatasetItem, ResearchDataset

EMB_DECIMALS = 6


@dataclass
class PoolRecord:
    item_id: str
    query: str
    candidates: list[Candidate]
    query_embedding: list[float] | None
    retrieval_ms: float | None
    max_semantic_similarity: float | None
    pool_hash: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "query": self.query,
            "pool_hash": self.pool_hash or pool_hash(self.candidates),
            "retrieval_ms": self.retrieval_ms,
            "max_semantic_similarity": self.max_semantic_similarity,
            "query_embedding": self.query_embedding,
            "extra": self.extra,
            "candidates": [candidate_to_json(c) for c in self.candidates],
        }

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> PoolRecord:
        cands = [candidate_from_json(c) for c in d["candidates"]]
        rec = cls(
            item_id=d["item_id"],
            query=d["query"],
            candidates=cands,
            query_embedding=d.get("query_embedding"),
            retrieval_ms=d.get("retrieval_ms"),
            max_semantic_similarity=d.get("max_semantic_similarity"),
            pool_hash=d.get("pool_hash", ""),
            extra=d.get("extra") or {},
        )
        actual = pool_hash(cands)
        if rec.pool_hash and rec.pool_hash != actual:
            raise ValueError(f"pool for {rec.item_id} was modified after freezing (hash mismatch)")
        rec.pool_hash = actual
        return rec


def _round_emb(e: Any) -> list[float] | None:
    if e is None:
        return None
    return [round(float(x), EMB_DECIMALS) for x in np.asarray(e, dtype=np.float64)]


def candidate_to_json(c: Candidate) -> dict[str, Any]:
    return {
        "chunk_id": c.chunk_id,
        "document_id": c.document_id,
        "text": c.text,
        "token_count": c.token_count,
        "relevance": c.relevance,
        "section": c.section,
        "page_start": c.page_start,
        "page_end": c.page_end,
        "metadata": c.metadata,
        "embedding": _round_emb(c.embedding),
    }


def candidate_from_json(d: dict[str, Any]) -> Candidate:
    emb = d.get("embedding")
    return Candidate(
        chunk_id=d["chunk_id"],
        text=d["text"],
        token_count=int(d["token_count"]),
        relevance=float(d["relevance"]),
        document_id=d.get("document_id", ""),
        section=d.get("section"),
        page_start=d.get("page_start"),
        page_end=d.get("page_end"),
        embedding=None if emb is None else np.asarray(emb, dtype=np.float32),
        metadata=d.get("metadata") or {},
    )


def pool_hash(cands: list[Candidate]) -> str:
    """Hash of everything a strategy can see (order-independent: strategies sort deterministically)."""
    rows = sorted(
        json.dumps(
            {k: v for k, v in candidate_to_json(c).items() if k != "metadata"} | {"doc_key": c.metadata.get("doc_key")},
            sort_keys=True,
        )
        for c in cands
    )
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()


# ----------------------------------------------------------------------------- freezing (needs the DB)
@dataclass
class Resolution:
    doc_ids: dict[str, uuid.UUID]  # doc_key -> Document.id
    missing: dict[str, str]  # doc_key -> reason


async def resolve_corpus(db: Any, ds: ResearchDataset, collection_id: uuid.UUID | None) -> Resolution:
    """Map corpus doc_keys to READY documents: sha256, then publication DOI, then exact title."""
    from sqlalchemy import select

    from app.models import CollectionPublication, Document, DocumentStatus, Publication

    stmt = select(Document, Publication).outerjoin(Publication, Publication.id == Document.publication_id)
    if collection_id is not None:
        stmt = stmt.join(CollectionPublication, CollectionPublication.publication_id == Document.publication_id).where(
            CollectionPublication.collection_id == collection_id
        )
    rows = (await db.execute(stmt)).all()
    found: dict[str, uuid.UUID] = {}
    missing: dict[str, str] = {}
    for d in ds.corpus:
        cands = []
        for doc, pub in rows:
            if (
                (d.sha256 and doc.sha256 == d.sha256)
                or (d.doi and pub is not None and (pub.doi or "").lower() == d.doi.lower())
                or (doc.title.strip().lower() == d.title.strip().lower())
                or (pub is not None and pub.title.strip().lower() == d.title.strip().lower())
            ):
                cands.append(doc)
        ready = [c for c in cands if c.status == DocumentStatus.READY]
        if ready:
            found[d.doc_key] = sorted(ready, key=lambda x: (x.processed_at or x.created_at, str(x.id)))[-1].id
        elif cands:
            missing[d.doc_key] = f"document found but status is {cands[0].status.value}: {cands[0].error_message or ''}"
        else:
            missing[d.doc_key] = "no matching document (sha256 / DOI / title) is ingested"
    return Resolution(found, missing)


async def freeze_pools(
    db: Any, ds: ResearchDataset, items: list[DatasetItem], resolution: Resolution, pool_size: int
) -> tuple[list[PoolRecord], list[dict[str, Any]]]:
    """Run hybrid retrieval once per item over the whole resolved corpus. Returns (pools, errors)."""
    from app.retrieval.hybrid import retrieve

    key_by_id = {str(v): k for k, v in resolution.doc_ids.items()}
    scope = sorted(resolution.doc_ids.values(), key=str)
    pools: list[PoolRecord] = []
    errors: list[dict[str, Any]] = []
    for it in items:
        missing = [d for d in it.required_documents if d in resolution.missing]
        if missing:
            errors.append(
                {
                    "stage": "freeze_pools",
                    "item_id": it.id,
                    "error": "required document(s) unavailable",
                    "detail": {d: resolution.missing[d] for d in missing},
                }
            )
            continue
        t0 = time.perf_counter()
        res = await retrieve(db, it.question, scope, k=pool_size)
        ms = (time.perf_counter() - t0) * 1000
        cands = []
        for rc in res.chunks:
            c = rc.to_candidate()
            meta = dict(c.metadata) | {
                "doc_key": key_by_id.get(c.document_id),
                "section_title": rc.chunk.section_title,
                "fused_score": rc.fused_score,
                "rerank_score": rc.rerank_score,
                "semantic_rank": rc.semantic_rank,
                "lexical_rank": rc.lexical_rank,
            }
            cands.append(
                Candidate(
                    chunk_id=c.chunk_id,
                    text=c.text,
                    token_count=c.token_count,
                    relevance=c.relevance,
                    document_id=c.document_id,
                    section=c.section,
                    page_start=c.page_start,
                    page_end=c.page_end,
                    embedding=None if c.embedding is None else np.asarray(_round_emb(c.embedding), dtype=np.float32),
                    metadata=meta,
                )
            )
        rec = PoolRecord(
            item_id=it.id,
            query=it.question,
            candidates=cands,
            query_embedding=_round_emb(res.query_embedding),
            retrieval_ms=ms,
            max_semantic_similarity=res.max_semantic_similarity,
            extra={"scope_documents": len(scope)},
        )
        rec.pool_hash = pool_hash(cands)
        pools.append(rec)
        await db.rollback()  # release the SET LOCAL transaction between questions
    return pools, errors
