"""Experiment execution: (query x strategy x budget) grid over a research collection.

Retrieval is performed once per query and shared across strategies and budgets,
so differences between cells are attributable to the context-selection step only.
"""

from __future__ import annotations

import statistics
import time
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession

from app.collections.service import collection_document_ids
from app.core.config import get_settings
from app.core.logging import get_logger
from app.embeddings.provider import get_embedding_provider
from app.evaluation.metrics import context_metrics
from app.llm.factory import get_llm
from app.models import Experiment, ExperimentResult, ExperimentRun, RunStatus
from app.optimization.base import OptimizationRequest
from app.optimization.registry import get_strategy
from app.rag.prompt import SYSTEM_PROMPT, build_user_prompt, prompt_overhead_tokens
from app.retrieval.hybrid import retrieve

log = get_logger(__name__)


def summarize(results: list[ExperimentResult]) -> dict[str, Any]:
    """Mean / std per (strategy, budget, metric) over available values only."""
    groups: defaultdict[tuple[str, int], defaultdict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    unavailable: dict[str, str] = {}
    for r in results:
        for name, m in r.metrics.items():
            if m.get("available") and m.get("value") is not None:
                groups[(r.strategy, r.budget)][name].append(float(m["value"]))
            elif m.get("reason"):
                unavailable.setdefault(name, m["reason"])
    rows: list[dict[str, Any]] = []
    available: set[str] = set()
    for (strategy, budget), metrics in sorted(groups.items()):
        available.update(metrics)
        rows.append(
            {
                "strategy": strategy,
                "budget": budget,
                "n": max((len(v) for v in metrics.values()), default=0),
                "metrics": {
                    k: {
                        "mean": statistics.fmean(v),
                        "std": statistics.pstdev(v) if len(v) > 1 else 0.0,
                        "n": len(v),
                    }
                    for k, v in metrics.items()
                },
            }
        )
    return {
        "rows": rows,
        "unavailable_metrics": {k: v for k, v in unavailable.items() if k not in available},
        "embedding_model": get_embedding_provider().model_name,
    }


async def execute_run(db: AsyncSession, run_id: uuid.UUID) -> ExperimentRun:
    run = await db.get(ExperimentRun, run_id)
    if run is None:
        raise ValueError(f"run {run_id} not found")
    exp = await db.get(Experiment, run.experiment_id)
    assert exp is not None
    s = get_settings()
    run.status, run.started_at, run.error_message = RunStatus.RUNNING, datetime.now(UTC), None
    await db.commit()
    try:
        np.random.seed(exp.seed)  # strategies are deterministic; seed kept for future stochastic ones
        doc_ids = await collection_document_ids(db, exp.collection_id) if exp.collection_id else None
        if doc_ids is not None and not doc_ids:
            raise ValueError("The experiment collection has no processed (ready) documents")
        llm = get_llm() if exp.generate_answers else None
        if exp.generate_answers and llm is None:
            raise ValueError("generate_answers=true but no LLM provider is configured")
        results: list[ExperimentResult] = []
        for qi, item in enumerate(exp.dataset):
            query = item["query"]
            retrieval = await retrieve(db, query, doc_ids)
            pool = [r.to_candidate() for r in retrieval.chunks]
            relevant = [str(x) for x in item.get("relevant_chunk_ids") or []] or None
            for strategy in exp.strategies:
                strat = get_strategy(strategy)
                params = (exp.strategy_params or {}).get(strategy, {})
                for budget in exp.budgets:
                    t0 = time.perf_counter()
                    res = strat.run(OptimizationRequest(query, pool, budget, retrieval.query_embedding, params))
                    answer, out_tokens = None, None
                    if llm is not None and res.selected:
                        resp = await llm.generate(SYSTEM_PROMPT, build_user_prompt(query, res.selected))
                        answer, out_tokens = resp.text, resp.output_tokens
                    latency = (time.perf_counter() - t0) * 1000
                    metrics = context_metrics(
                        selected=res.selected,
                        pool=pool,
                        budget=budget,
                        latency_ms=latency,
                        relevant_ids=relevant,
                        answer=answer,
                        reference_answer=item.get("reference_answer"),
                        answer_generated=answer is not None,
                        prompt_overhead_tokens=prompt_overhead_tokens(query),
                        output_tokens=out_tokens,
                        prices=(s.llm_input_price_per_mtok, s.llm_output_price_per_mtok),
                    )
                    row = ExperimentResult(
                        run_id=run.id,
                        query_index=qi,
                        query=query,
                        strategy=strategy,
                        budget=budget,
                        selected_chunk_ids=res.selected_ids,
                        context_tokens=res.total_tokens,
                        latency_ms=latency,
                        metrics=metrics,
                        answer=answer,
                    )
                    db.add(row)
                    results.append(row)
            await db.flush()
        run.summary = summarize(results)
        run.status, run.finished_at = RunStatus.COMPLETED, datetime.now(UTC)
        await db.commit()
        log.info("experiment_completed", run_id=str(run.id), cells=len(results))
    except Exception as exc:
        await db.rollback()
        run = await db.get(ExperimentRun, run_id)
        assert run is not None
        run.status, run.finished_at = RunStatus.FAILED, datetime.now(UTC)
        run.error_message = f"{exc.__class__.__name__}: {exc}"[:2000]
        await db.commit()
        log.warning("experiment_failed", run_id=str(run_id), error=str(exc))
    return run
