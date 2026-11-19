"""Hybrid candidate retrieval: pgvector cosine similarity + PostgreSQL full-text search,
fused with weighted Reciprocal Rank Fusion, optionally reranked by a cross-encoder.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray
from sqlalchemy import Select, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.embeddings.provider import get_embedding_provider
from app.embeddings.reranker import get_reranker
from app.models import Document, DocumentChunk, DocumentStatus
from app.optimization.base import Candidate
from app.optimization.similarity import normalize_scores


@dataclass
class RetrievedChunk:
    chunk: DocumentChunk
    document_title: str
    publication_id: uuid.UUID | None
    semantic_similarity: float | None = None
    lexical_score: float | None = None
    semantic_rank: int | None = None
    lexical_rank: int | None = None
    fused_score: float = 0.0
    rerank_score: float | None = None
    relevance: float = 0.0  # normalized [0,1] - the optimizer input
    embedding: NDArray[np.float32] | None = field(default=None, repr=False)

    def to_candidate(self) -> Candidate:
        c = self.chunk
        return Candidate(
            chunk_id=str(c.id),
            text=c.text,
            token_count=c.token_count,
            relevance=self.relevance,
            document_id=str(c.document_id),
            section=c.section,
            page_start=c.page_start,
            page_end=c.page_end,
            embedding=self.embedding,
            metadata={
                "document_title": self.document_title,
                "semantic_similarity": self.semantic_similarity,
                "lexical_score": self.lexical_score,
            },
        )


@dataclass
class RetrievalResult:
    query_embedding: NDArray[np.float32]
    chunks: list[RetrievedChunk]
    max_semantic_similarity: float


def _scope(stmt: Select, document_ids: list[uuid.UUID] | None) -> Select:
    stmt = stmt.join(Document, Document.id == DocumentChunk.document_id).where(Document.status == DocumentStatus.READY)
    if document_ids is not None:
        stmt = stmt.where(DocumentChunk.document_id.in_(document_ids))
    return stmt


async def retrieve(
    db: AsyncSession,
    query: str,
    document_ids: list[uuid.UUID] | None,
    k: int | None = None,
    query_embedding: NDArray[np.float32] | None = None,
) -> RetrievalResult:
    s = get_settings()
    k = k or s.retrieval_candidates
    qvec = query_embedding if query_embedding is not None else get_embedding_provider().embed_one(query)
    if document_ids is not None and not document_ids:
        return RetrievalResult(qvec, [], 0.0)

    await db.execute(text("SET LOCAL hnsw.ef_search = 200"))
    distance = DocumentChunk.embedding.cosine_distance(qvec.tolist())
    sem_rows = (
        await db.execute(
            _scope(
                select(DocumentChunk, Document.title, Document.publication_id, distance.label("dist")),
                document_ids,
            )
            .where(DocumentChunk.embedding.is_not(None))
            .order_by(distance, DocumentChunk.id)
            .limit(k)
        )
    ).all()

    tsq = func.websearch_to_tsquery("english", query)
    rank = func.ts_rank_cd(DocumentChunk.tsv, tsq, 32)
    lex_rows = (
        await db.execute(
            _scope(
                select(DocumentChunk, Document.title, Document.publication_id, rank.label("rank")),
                document_ids,
            )
            .where(DocumentChunk.tsv.op("@@")(tsq))
            .order_by(rank.desc(), DocumentChunk.id)
            .limit(k)
        )
    ).all()

    merged: dict[uuid.UUID, RetrievedChunk] = {}
    for i, (chunk, title, pub_id, dist) in enumerate(sem_rows, start=1):
        merged[chunk.id] = RetrievedChunk(chunk, title, pub_id, semantic_similarity=1.0 - float(dist), semantic_rank=i)
    for i, (chunk, title, pub_id, r) in enumerate(lex_rows, start=1):
        rc = merged.setdefault(chunk.id, RetrievedChunk(chunk, title, pub_id))
        rc.lexical_score, rc.lexical_rank = float(r), i

    w = s.hybrid_semantic_weight
    for rc in merged.values():
        sem = w / (s.rrf_k + rc.semantic_rank) if rc.semantic_rank else 0.0
        lex = (1 - w) / (s.rrf_k + rc.lexical_rank) if rc.lexical_rank else 0.0
        rc.fused_score = sem + lex
        if rc.chunk.embedding is not None:
            rc.embedding = np.asarray(rc.chunk.embedding, dtype=np.float32)
            if rc.semantic_similarity is None:
                rc.semantic_similarity = float(
                    np.dot(rc.embedding, qvec) / ((np.linalg.norm(rc.embedding) * np.linalg.norm(qvec)) or 1.0)
                )

    ranked = sorted(merged.values(), key=lambda r: (-r.fused_score, str(r.chunk.id)))[:k]

    reranker = get_reranker()
    if reranker is not None and ranked:
        scores = reranker.score(query, [r.chunk.text for r in ranked])
        for r, sc in zip(ranked, scores, strict=True):
            r.rerank_score = sc
        ranked.sort(key=lambda r: (-(r.rerank_score or 0.0), str(r.chunk.id)))
        base = [r.rerank_score or 0.0 for r in ranked]
    else:
        base = [r.fused_score for r in ranked]
    for r, rel in zip(ranked, normalize_scores(base), strict=True):
        r.relevance = rel

    max_sim = max((r.semantic_similarity or 0.0 for r in ranked), default=0.0)
    return RetrievalResult(qvec, ranked, max_sim)
