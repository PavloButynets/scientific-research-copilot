import uuid

from fastapi import APIRouter

from app.api.deps import DB
from app.optimization.registry import list_strategies
from app.rag import service as rag
from app.retrieval.hybrid import retrieve
from app.schemas.optimization import (
    CompareRequest,
    CompareResponse,
    ContextMetrics,
    OptimizeRequest,
    OptimizeResponse,
    ParamSpec,
    RejectedOut,
    SelectedChunk,
    StrategyOut,
)

router = APIRouter(prefix="/optimization", tags=["optimization"])


@router.get("/strategies", response_model=list[StrategyOut])
async def strategies() -> list[StrategyOut]:
    return [
        StrategyOut(
            name=s.name,
            label=s.label,
            description=s.description,
            params=[ParamSpec(**p, default=s.default_params.get(p["name"])) for p in s.param_specs],
        )
        for s in list_strategies()
    ]


def _response(query: str, build: rag.ContextBuild) -> OptimizeResponse:
    res = build.result
    steps = {s.chunk_id: s for s in res.steps}
    selected = []
    for c in res.selected:
        st = steps[c.chunk_id]
        selected.append(
            SelectedChunk(
                chunk_id=uuid.UUID(c.chunk_id),
                document_id=uuid.UUID(c.document_id),
                document_title=c.metadata.get("document_title") or "",
                text=c.text,
                token_count=c.token_count,
                relevance=c.relevance,
                section=c.section,
                page_start=c.page_start,
                page_end=c.page_end,
                step=st.step,
                marginal_gain=st.marginal_gain,
                gain_per_token=st.gain_per_token,
                components=st.components,
            )
        )
    return OptimizeResponse(
        strategy=res.strategy,
        params=res.params,
        query=query,
        candidate_count=len(build.candidates),
        selected=selected,
        rejected=[RejectedOut(chunk_id=uuid.UUID(r.chunk_id), reason=r.reason) for r in res.rejected],
        objective_value=res.objective_value,
        runtime_ms=res.runtime_ms,
        retrieval_ms=build.retrieval_ms,
        metrics=ContextMetrics(**rag.context_summary(build)),
        notes=res.notes,
    )


@router.post("/run", response_model=OptimizeResponse)
async def run(db: DB, body: OptimizeRequest) -> OptimizeResponse:
    """Retrieve candidates and run one context-selection strategy, returning full diagnostics."""
    doc_ids = await rag.scope_document_ids(db, body.collection_id, body.document_ids)
    build = await rag.build_context(db, body.query, doc_ids, body.strategy, body.budget, body.params, k=body.candidates)
    return _response(body.query, build)


@router.post("/compare", response_model=CompareResponse)
async def compare(db: DB, body: CompareRequest) -> CompareResponse:
    """Run several strategies on the *same* retrieved candidate pool."""
    for name in body.strategies:
        rag.resolve_strategy(name)
    doc_ids = await rag.scope_document_ids(db, body.collection_id, body.document_ids)
    retrieval = await retrieve(db, body.query, doc_ids, body.candidates)
    results = []
    for name in body.strategies:
        build = await rag.build_context(
            db, body.query, doc_ids, name, body.budget, body.params.get(name, {}), retrieval=retrieval
        )
        results.append(_response(body.query, build))
    return CompareResponse(query=body.query, candidate_count=len(retrieval.chunks), results=results)
