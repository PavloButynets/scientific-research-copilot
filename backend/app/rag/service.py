"""RAG orchestration: retrieve -> optimize context -> generate -> attribute citations -> persist."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.collections.service import collection_document_ids
from app.core.config import get_settings
from app.core.errors import NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.evaluation.metrics import citation_markers, citation_validity, pool_coverage, redundancy
from app.llm.base import LLMError, LLMRefusalError
from app.llm.factory import get_llm
from app.models import AnalysisMessage, AnalysisSession, Citation
from app.optimization.base import Candidate, OptimizationRequest, OptimizationResult
from app.optimization.registry import get_strategy, strategy_names
from app.rag.prompt import INSUFFICIENT, SYSTEM_PROMPT, build_user_prompt
from app.retrieval.hybrid import RetrievalResult, retrieve

log = get_logger(__name__)


@dataclass
class ContextBuild:
    retrieval: RetrievalResult
    candidates: list[Candidate]
    result: OptimizationResult
    retrieval_ms: float


def resolve_strategy(name: str):
    if name not in strategy_names():
        raise ValidationAppError(f"Unknown strategy '{name}'", details={"available": strategy_names()})
    return get_strategy(name)


async def scope_document_ids(
    db: AsyncSession, collection_id: uuid.UUID | None, document_ids: list[uuid.UUID] | None
) -> list[uuid.UUID] | None:
    if document_ids:
        return document_ids
    if collection_id is not None:
        return await collection_document_ids(db, collection_id)
    return None


async def build_context(
    db: AsyncSession,
    query: str,
    doc_ids: list[uuid.UUID] | None,
    strategy: str,
    budget: int,
    params: dict[str, Any],
    k: int | None = None,
    retrieval: RetrievalResult | None = None,
) -> ContextBuild:
    strat = resolve_strategy(strategy)
    t0 = time.perf_counter()
    retrieval = retrieval or await retrieve(db, query, doc_ids, k)
    retrieval_ms = (time.perf_counter() - t0) * 1000
    candidates = [r.to_candidate() for r in retrieval.chunks]
    result = strat.run(OptimizationRequest(query, candidates, budget, retrieval.query_embedding, params))
    return ContextBuild(retrieval, candidates, result, retrieval_ms)


def context_summary(build: ContextBuild) -> dict[str, Any]:
    sel = build.result.selected
    sections: dict[str, int] = {}
    for c in sel:
        sections[c.section or "other"] = sections.get(c.section or "other", 0) + 1
    return {
        "context_tokens": build.result.total_tokens,
        "budget": build.result.budget,
        "budget_utilization": build.result.budget_utilization,
        "chunk_count": len(sel),
        "redundancy": redundancy(sel),
        "coverage": pool_coverage(sel, build.candidates),
        "section_distribution": sections,
        "document_count": len({c.document_id for c in sel}),
    }


def _extractive_answer(context: list[Candidate], strategy: str) -> str:
    lines = [
        "**Extractive mode - no AI-generated answer.** No LLM provider is configured (or extractive "
        f"mode was requested), so these are the most relevant passages selected by `{strategy}`. "
        "Read them as evidence, not as a synthesized answer.",
        "",
    ]
    for i, c in enumerate(context, start=1):
        snippet = c.text if len(c.text) <= 600 else c.text[:600].rsplit(" ", 1)[0] + " ..."
        lines.append(f"[{i}] {snippet}")
        lines.append("")
    return "\n".join(lines).strip()


async def ask(
    db: AsyncSession,
    session_id: uuid.UUID,
    question: str,
    strategy: str,
    budget: int,
    params: dict[str, Any],
    mode: str = "auto",
) -> tuple[AnalysisMessage, AnalysisMessage]:
    session = await db.get(AnalysisSession, session_id)
    if session is None:
        raise NotFoundError("Analysis session not found")

    t0 = time.perf_counter()
    doc_ids = await scope_document_ids(db, session.collection_id, None)
    build = await build_context(db, question, doc_ids, strategy, budget, params)
    context = build.result.selected
    llm = get_llm()
    want_generate = mode == "generate" or (mode == "auto" and llm is not None)
    if mode == "generate" and llm is None:
        raise ValidationAppError("Generation requested but no LLM provider is configured")

    user_msg = AnalysisMessage(session_id=session.id, role="user", content=question)
    db.add(user_msg)

    diagnostics: dict[str, Any] = {
        "retrieval_ms": build.retrieval_ms,
        "optimizer_ms": build.result.runtime_ms,
        "candidate_count": len(build.candidates),
        "max_semantic_similarity": build.retrieval.max_semantic_similarity,
        "context": context_summary(build),
        "strategy_params": build.result.params,
        "objective_value": build.result.objective_value,
        "scope_document_count": None if doc_ids is None else len(doc_ids),
    }
    usage: dict[str, Any] | None = None
    llm_model: str | None = None
    cited: set[int] = set()

    if not context or build.retrieval.max_semantic_similarity < s_min_similarity():
        answer_mode = "insufficient_evidence"
        if doc_ids is not None and not doc_ids:
            content = (
                "I cannot answer this yet: the selected collection has no processed documents. "
                "Import or upload PDFs and wait until their status is *ready*."
            )
        else:
            content = (
                "I could not find sufficient supporting evidence in the ingested documents to answer "
                "this question, so I will not attempt an answer."
            )
        context = []
    elif want_generate:
        assert llm is not None
        try:
            resp = await llm.generate(SYSTEM_PROMPT, build_user_prompt(question, context))
        except LLMRefusalError as exc:
            raise ValidationAppError(str(exc)) from exc
        except LLMError as exc:
            from app.core.errors import ExternalServiceError

            raise ExternalServiceError(str(exc)) from exc
        llm_model = resp.model
        usage = {
            "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens,
            "stop_reason": resp.stop_reason,
        }
        if resp.text.strip().startswith(INSUFFICIENT):
            answer_mode = "insufficient_evidence"
            reason = resp.text.strip()[len(INSUFFICIENT) :].strip()
            content = "The retrieved evidence is insufficient to answer this question." + (
                f" {reason}" if reason else ""
            )
        else:
            answer_mode = "generated"
            content = resp.text
            markers = citation_markers(content)
            cited = {m for m in markers if 1 <= m <= len(context)}
            invalid = sorted({m for m in markers if not 1 <= m <= len(context)})
            diagnostics["citation_validity"] = citation_validity(content, len(context))
            diagnostics["invalid_citation_markers"] = invalid
            if not markers:
                diagnostics["warning"] = "The model answer contains no citation markers."
    else:
        answer_mode = "extractive"
        content = _extractive_answer(context, strategy)
        cited = set(range(1, len(context) + 1))

    latency = (time.perf_counter() - t0) * 1000
    answer = AnalysisMessage(
        session_id=session.id,
        role="assistant",
        content=content,
        answer_mode=answer_mode,
        strategy=strategy,
        token_budget=budget,
        context_tokens=sum(c.token_count for c in context),
        latency_ms=latency,
        llm_model=llm_model,
        usage=usage,
        diagnostics=diagnostics,
    )
    db.add(answer)
    await db.flush()
    for i, c in enumerate(context, start=1):
        db.add(
            Citation(
                message_id=answer.id,
                chunk_id=uuid.UUID(c.chunk_id),
                document_id=uuid.UUID(c.document_id),
                marker=i,
                excerpt=c.text,
                page_start=c.page_start,
                page_end=c.page_end,
                score=c.relevance,
                cited_in_answer=i in cited,
            )
        )
    if session.title == "New analysis":
        session.title = question[:120]
    await db.commit()
    await db.refresh(user_msg)
    await db.refresh(answer, attribute_names=["citations"])
    log.info("rag_answer", mode=answer_mode, strategy=strategy, latency_ms=round(latency, 1))
    return user_msg, answer


def s_min_similarity() -> float:
    return get_settings().min_evidence_similarity
