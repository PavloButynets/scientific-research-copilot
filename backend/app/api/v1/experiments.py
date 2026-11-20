import uuid

from fastapi import APIRouter, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DB
from app.collections.service import get_collection
from app.core.errors import NotFoundError, ValidationAppError
from app.models import Experiment, ExperimentRun, RunStatus
from app.optimization.registry import strategy_names
from app.schemas.experiment import ExperimentCreate, ExperimentOut, ResultOut, RunDetail, RunOut
from app.workers.tasks import enqueue_experiment

router = APIRouter(prefix="/experiments", tags=["experiments"])


def _exp_out(e: Experiment) -> ExperimentOut:
    out = ExperimentOut.model_validate(e)
    out.run_count = len(e.runs)
    out.last_run_status = e.runs[-1].status if e.runs else None
    return out


@router.get("", response_model=list[ExperimentOut])
async def list_experiments(db: DB) -> list[ExperimentOut]:
    rows = await db.scalars(
        select(Experiment).options(selectinload(Experiment.runs)).order_by(Experiment.created_at.desc())
    )
    return [_exp_out(e) for e in rows]


@router.post("", response_model=ExperimentOut, status_code=status.HTTP_201_CREATED)
async def create(db: DB, body: ExperimentCreate) -> ExperimentOut:
    unknown = [s for s in body.strategies if s not in strategy_names()]
    if unknown:
        raise ValidationAppError(f"Unknown strategies: {unknown}", details={"available": strategy_names()})
    if any(b <= 0 or b > 100_000 for b in body.budgets):
        raise ValidationAppError("Budgets must be in (0, 100000]")
    if body.collection_id:
        await get_collection(db, body.collection_id)
    e = Experiment(
        name=body.name,
        description=body.description,
        collection_id=body.collection_id,
        strategies=list(dict.fromkeys(body.strategies)),
        budgets=sorted(set(body.budgets)),
        strategy_params=body.strategy_params,
        dataset=[d.model_dump(mode="json") for d in body.dataset],
        generate_answers=body.generate_answers,
        seed=body.seed,
    )
    db.add(e)
    await db.commit()
    e = await db.scalar(select(Experiment).where(Experiment.id == e.id).options(selectinload(Experiment.runs)))
    assert e is not None
    return _exp_out(e)


async def _get(db: DB, experiment_id: uuid.UUID) -> Experiment:
    e = await db.scalar(select(Experiment).where(Experiment.id == experiment_id).options(selectinload(Experiment.runs)))
    if e is None:
        raise NotFoundError("Experiment not found")
    return e


@router.get("/{experiment_id}", response_model=ExperimentOut)
async def get_one(db: DB, experiment_id: uuid.UUID) -> ExperimentOut:
    return _exp_out(await _get(db, experiment_id))


@router.delete("/{experiment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(db: DB, experiment_id: uuid.UUID) -> None:
    await db.delete(await _get(db, experiment_id))
    await db.commit()


@router.post("/{experiment_id}/runs", response_model=RunOut, status_code=status.HTTP_202_ACCEPTED)
async def start_run(db: DB, experiment_id: uuid.UUID) -> RunOut:
    e = await _get(db, experiment_id)
    run = ExperimentRun(
        experiment_id=e.id,
        status=RunStatus.QUEUED,
        config_snapshot={
            "strategies": e.strategies,
            "budgets": e.budgets,
            "strategy_params": e.strategy_params,
            "dataset_size": len(e.dataset),
            "collection_id": str(e.collection_id) if e.collection_id else None,
            "generate_answers": e.generate_answers,
            "seed": e.seed,
        },
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    enqueue_experiment(run.id)
    return RunOut.model_validate(run)


@router.get("/{experiment_id}/runs", response_model=list[RunOut])
async def list_runs(db: DB, experiment_id: uuid.UUID) -> list[RunOut]:
    e = await _get(db, experiment_id)
    return [RunOut.model_validate(r) for r in sorted(e.runs, key=lambda r: r.created_at, reverse=True)]


@router.get("/runs/{run_id}", response_model=RunDetail)
async def get_run(db: DB, run_id: uuid.UUID) -> RunDetail:
    run = await db.scalar(
        select(ExperimentRun).where(ExperimentRun.id == run_id).options(selectinload(ExperimentRun.results))
    )
    if run is None:
        raise NotFoundError("Experiment run not found")
    results = sorted(run.results, key=lambda r: (r.query_index, r.strategy, r.budget))
    return RunDetail(**RunOut.model_validate(run).model_dump(), results=[ResultOut.model_validate(r) for r in results])
