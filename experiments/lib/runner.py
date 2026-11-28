"""Experiment orchestration with checkpoints: pools -> selection -> (generation) -> (judge) -> metrics.

Each stage appends one JSONL record per unit of work, so an interrupted run resumes where it stopped
(``--resume``) and stored answers can be re-evaluated without calling the LLM again (``reevaluate``).
"""

from __future__ import annotations

import asyncio
import csv
import random
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from app.optimization.base import Candidate, OptimizationRequest, relevance_order
from app.optimization.registry import get_strategy
from app.rag.prompt import prompt_overhead_tokens
from experiments.lib import artifacts as art
from experiments.lib.config import Arm, ExperimentConfig, config_hash
from experiments.lib.dataset import (
    DatasetItem,
    ResearchDataset,
    dataset_hash,
    document_clusters,
    summary,
    warnings_for,
)
from experiments.lib.llm import (
    JUDGE_METRICS,
    JudgeParseError,
    abstained_judge_metrics,
    generation_prompt,
    judge_metrics,
    judge_prompt,
    make_provider,
    parse_verdict,
    response_record,
)
from experiments.lib.metrics import MatchConfig, Metric, answer_metrics, context_metrics, is_abstention, m
from experiments.lib.pools import PoolRecord

Evaluation = Literal["context", "full"]
NO_CONTEXT_ANSWER = "INSUFFICIENT_EVIDENCE\nNo context was selected within the budget."


@dataclass
class Run:
    cfg: ExperimentConfig
    ds: ResearchDataset
    items: list[DatasetItem]
    dir: Path
    split: str
    evaluation: Evaluation
    dataset_path: Path
    manifest: dict[str, Any] = field(default_factory=dict)

    @property
    def match(self) -> MatchConfig:
        return MatchConfig(
            containment=float(self.cfg.matching.get("containment", 0.6)),
            page_tolerance=int(self.cfg.matching.get("page_tolerance", 0)),
        )

    def path(self, name: str) -> Path:
        return self.dir / name


def cell_key(*parts: Any) -> str:
    return "|".join(str(p) for p in parts)


# ----------------------------------------------------------------------------- setup
def open_run(
    cfg: ExperimentConfig,
    ds: ResearchDataset,
    dataset_path: Path,
    split: str,
    evaluation: Evaluation,
    output: Path,
    resume: Path | None = None,
) -> Run:
    items = sorted(ds.items_for(split), key=lambda it: it.id)
    if not items:
        raise ValueError(f"split {split!r} has no items")
    if resume is not None:
        run_dir = resume
        old = art.read_json(run_dir / "manifest.json")
        if old["dataset"]["sha256"] != dataset_hash(dataset_path):
            raise ValueError("cannot resume: the dataset changed since the run started")
        if old["config_sha256"] != config_hash(cfg):
            raise ValueError("cannot resume: the experiment config changed since the run started")
        if old["split"] != split or old["evaluation"] != evaluation:
            raise ValueError("cannot resume: split or evaluation mode differs from the original run")
        manifest = old | {"resumed_at": [*old.get("resumed_at", []), art.utcnow()], "status": "running"}
    else:
        run_dir = art.new_run_dir(output, f"{cfg.name}_{split}_{evaluation}")
        manifest = art.new_manifest(
            name=cfg.name,
            status="running",
            split=split,
            evaluation=evaluation,
            seed=cfg.seed,
            config_sha256=config_hash(cfg),
            dataset={
                "path": str(dataset_path),
                "name": ds.name,
                "version": ds.version,
                "sha256": dataset_hash(dataset_path),
                "is_demo": ds.is_demo,
                "items_in_split": len(items),
                "unreviewed_items_in_split": sum(1 for it in items if not it.annotation.reviewed),
            },
            models={
                "generation": cfg.generation.model_dump() if evaluation == "full" and cfg.generation.enabled else None,
                "judge": cfg.judge.model_dump() if evaluation == "full" and cfg.judge.enabled else None,
            },
            prompts=_prompt_templates(),
        )
        art.write_json(run_dir / "config.json", cfg.model_dump(mode="json"))
        art.write_json(
            run_dir / "dataset-summary.json", summary(ds) | {"warnings": warnings_for(ds), "split_used": split}
        )
    run = Run(cfg, ds, items, run_dir, split, evaluation, dataset_path, manifest)
    art.write_json(run.path("manifest.json"), manifest)
    return run


def _prompt_templates() -> dict[str, str]:
    from app.rag.prompt import SYSTEM_PROMPT
    from experiments.lib.llm import JUDGE_SYSTEM

    return {"generation_system": SYSTEM_PROMPT, "judge_system": JUDGE_SYSTEM}


def log_error(run: Run, stage: str, error: BaseException | str, **ctx: Any) -> None:
    with art.JsonlWriter(run.path("errors.jsonl")) as w:
        w.write({"stage": stage, "error": str(error), "type": type(error).__name__, "at": art.utcnow(), **ctx})


# ----------------------------------------------------------------------------- pools
def load_pools(path: Path) -> dict[str, PoolRecord]:
    return {r["item_id"]: PoolRecord.from_json(r) for r in art.read_jsonl(path)}


async def freeze(run: Run, collection_id: uuid.UUID | None) -> dict[str, PoolRecord]:
    from app.db.session import dispose_engine, get_sessionmaker
    from experiments.lib.pools import freeze_pools, resolve_corpus

    async with get_sessionmaker()() as db:
        resolution = await resolve_corpus(db, run.ds, collection_id)
        pools, errors = await freeze_pools(db, run.ds, run.items, resolution, run.cfg.pool_size)
    await dispose_engine()
    art.write_jsonl(run.path("candidates.jsonl"), (p.to_json() for p in pools))
    for e in errors:
        log_error(run, e.pop("stage"), e.pop("error"), **e)
    run.manifest["corpus_resolution"] = {
        "resolved": {k: str(v) for k, v in resolution.doc_ids.items()},
        "missing": resolution.missing,
        "collection_id": str(collection_id) if collection_id else None,
    }
    art.write_json(run.path("manifest.json"), run.manifest)
    return {p.item_id: p for p in pools}


def ensure_pools(run: Run, collection_id: uuid.UUID | None, pools_from: Path | None) -> dict[str, PoolRecord]:
    target = run.path("candidates.jsonl")
    if target.exists():
        return load_pools(target)
    if pools_from is not None:
        src = load_pools(pools_from)  # verifies every pool hash
        missing = [it.id for it in run.items if it.id not in src]
        art.write_jsonl(target, (src[it.id].to_json() for it in run.items if it.id in src))
        for i in missing:
            log_error(run, "freeze_pools", "item has no frozen pool in --pools file", item_id=i)
        run.manifest["pools_source"] = str(pools_from)
        art.write_json(run.path("manifest.json"), run.manifest)
        return load_pools(target)
    return asyncio.run(freeze(run, collection_id))


# ----------------------------------------------------------------------------- selection
def arm_pool(arm: Arm, pool: list[Candidate]) -> list[Candidate]:
    """Optional pool-size sensitivity: keep the top-n candidates by retrieval relevance."""
    n = arm.params.get("pool_size")
    return relevance_order(pool)[: int(n)] if n else list(pool)


def strategy_params(arm: Arm) -> dict[str, Any]:
    return {k: v for k, v in arm.params.items() if k != "pool_size"}


def select_all(
    run: Run, pools: dict[str, PoolRecord], on_record: Callable[[dict[str, Any]], None] | None = None
) -> dict[str, dict[str, Any]]:
    path = run.path("selections.jsonl")
    done = {r["key"]: r for r in art.read_jsonl(path)}
    with art.JsonlWriter(path) as w:
        for it in run.items:
            pool = pools.get(it.id)
            if pool is None:
                continue
            for budget in run.cfg.budgets:
                for arm in run.cfg.arms:
                    key = cell_key(it.id, arm.name, budget)
                    if key in done:
                        continue
                    cands = arm_pool(arm, pool.candidates)
                    res = get_strategy(arm.strategy).run(
                        OptimizationRequest(
                            it.question,
                            cands,
                            budget,
                            None if pool.query_embedding is None else _np(pool.query_embedding),
                            strategy_params(arm),
                        )
                    )
                    rec = {
                        "key": key,
                        "item_id": it.id,
                        "arm": arm.name,
                        "strategy": arm.strategy,
                        "budget": budget,
                        "pool_hash": pool.pool_hash,
                        "pool_size_used": len(cands),
                        "selected": res.selected_ids,
                        "context_tokens": res.total_tokens,
                        "optimizer_ms": res.runtime_ms,
                        "objective_value": res.objective_value,
                        "params": res.params,
                        "notes": res.notes,
                        "rejected": _count([r.reason for r in res.rejected]),
                        "steps": [
                            {"chunk_id": s.chunk_id, "gain": s.marginal_gain, "gain_per_token": s.gain_per_token}
                            for s in res.steps
                        ],
                    }
                    w.write(rec)
                    done[key] = rec
                    if on_record:
                        on_record(rec)
    return done


def _np(v: list[float]) -> Any:
    import numpy as np

    return np.asarray(v, dtype=np.float32)


def _count(xs: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in xs:
        out[x] = out.get(x, 0) + 1
    return out


def selected_candidates(pools: dict[str, PoolRecord], sel: dict[str, Any]) -> list[Candidate]:
    by_id = {c.chunk_id: c for c in pools[sel["item_id"]].candidates}
    return [by_id[i] for i in sel["selected"]]


# ----------------------------------------------------------------------------- generation
async def generate_all(
    run: Run, pools: dict[str, PoolRecord], selections: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    cfg = run.cfg.generation
    path = run.path("answers.jsonl")
    latest: dict[str, dict[str, Any]] = {}
    for r in art.read_jsonl(path):
        latest[r["key"]] = r
    todo = [
        (sel, rep)
        for sel in selections.values()
        for rep in range(cfg.repeats)
        if latest.get(cell_key(sel["key"], rep), {}).get("answer") is None
    ]
    if todo:
        provider = make_provider(cfg, "generation")
        random.Random(run.cfg.seed).shuffle(todo)  # controlled randomization of call order
        items = {it.id: it for it in run.items}
        with art.JsonlWriter(path) as w:
            for sel, rep in todo:
                key = cell_key(sel["key"], rep)
                ctx = selected_candidates(pools, sel)
                rec: dict[str, Any] = {"key": key, "selection_key": sel["key"], "repeat": rep}
                if not ctx:
                    rec |= {"answer": NO_CONTEXT_ANSWER, "generated": False, "generation_ms": 0.0}
                else:
                    system, user = generation_prompt(items[sel["item_id"]].question, ctx)
                    t0 = time.perf_counter()
                    try:
                        resp = await provider.generate(system, user)
                        rec |= {"answer": resp.text, "generated": True} | response_record(resp)
                    except Exception as exc:  # recorded, never hidden; retried on --resume
                        rec |= {"answer": None, "error": f"{type(exc).__name__}: {exc}"}
                        log_error(run, "generation", exc, key=key)
                    rec["generation_ms"] = (time.perf_counter() - t0) * 1000
                w.write(rec)
                latest[key] = rec
    return latest


async def judge_all(
    run: Run,
    pools: dict[str, PoolRecord],
    selections: dict[str, dict[str, Any]],
    answers: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    cfg = run.cfg.judge
    path = run.path("judgments.jsonl")
    latest: dict[str, dict[str, Any]] = {r["key"]: r for r in art.read_jsonl(path)}
    items = {it.id: it for it in run.items}
    todo = []
    for akey, ans in answers.items():
        sel = selections[ans["selection_key"]]
        item = items[sel["item_id"]]
        if not item.answerable or ans.get("answer") is None or is_abstention(ans["answer"]):
            continue
        for jr in range(cfg.repeats):
            if latest.get(cell_key(akey, jr), {}).get("verdict") is None:
                todo.append((akey, jr))
    if todo:
        provider = make_provider(cfg, "judge")
        random.Random(run.cfg.seed + 1).shuffle(todo)  # order independent of arm
        with art.JsonlWriter(path) as w:
            for akey, jr in todo:
                ans = answers[akey]
                sel = selections[ans["selection_key"]]
                item = items[sel["item_id"]]
                user = judge_prompt(item, selected_candidates(pools, sel), ans["answer"])
                from experiments.lib.llm import JUDGE_SYSTEM

                rec: dict[str, Any] = {
                    "key": cell_key(akey, jr),
                    "answer_key": akey,
                    "judge_repeat": jr,
                    "prompt": user,
                    "judge_model": cfg.model,
                    "judge_provider": cfg.provider,
                }
                try:
                    resp = await provider.generate(JUDGE_SYSTEM, user)
                    rec |= {"raw": resp.text} | response_record(resp)
                    rec["verdict"] = parse_verdict(resp.text).model_dump()
                except JudgeParseError as exc:
                    rec["verdict"] = None
                    rec["error"] = str(exc)
                    log_error(run, "judge_parse", exc, key=rec["key"])
                except Exception as exc:
                    rec["verdict"] = None
                    rec["error"] = f"{type(exc).__name__}: {exc}"
                    log_error(run, "judge", exc, key=rec["key"])
                w.write(rec)
                latest[rec["key"]] = rec
    return latest


# ----------------------------------------------------------------------------- metrics
META_COLUMNS = [
    "item_id", "split", "question_type", "difficulty", "scope", "answerable", "cluster", "pool_chunk_length",
    "arm", "arm_role", "strategy", "budget", "repeat",
]  # fmt: skip


def evaluate(
    run: Run,
    pools: dict[str, PoolRecord],
    selections: dict[str, dict[str, Any]],
    answers: dict[str, dict[str, Any]] | None,
    judgments: dict[str, dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Compute every metric from stored artifacts (deterministic, no network)."""
    from experiments.lib.llm import JudgeVerdict

    items = {it.id: it for it in run.items}
    arms = {a.name: a for a in run.cfg.arms}
    clusters = document_clusters(run.items)
    lengths = {k: _mean_len(p.candidates) for k, p in pools.items()}
    median_len = sorted(lengths.values())[len(lengths) // 2] if lengths else 0.0
    verdicts: dict[str, list[JudgeVerdict]] = {}
    for j in (judgments or {}).values():
        if j.get("verdict"):
            verdicts.setdefault(j["answer_key"], []).append(JudgeVerdict.model_validate(j["verdict"]))
    human: dict[str, list[dict[str, int]]] = {}
    for h in art.read_jsonl(run.path("human_scores.jsonl")):
        human.setdefault(h["answer_key"], []).append(h["scores"])
    gen = run.cfg.generation
    rows: list[dict[str, Any]] = []
    for sel in sorted(selections.values(), key=lambda s: s["key"]):
        item = items.get(sel["item_id"])
        if item is None:
            continue
        pool = pools[sel["item_id"]]
        arm = arms[sel["arm"]]
        cands = arm_pool(arm, pool.candidates)
        ctx = selected_candidates(pools, sel)
        cm = context_metrics(item, ctx, cands, sel["budget"], sel["optimizer_ms"], run.match)
        est_in = sel["context_tokens"] + prompt_overhead_tokens(item.question)
        base = {
            "item_id": item.id,
            "split": item.split.value,
            "question_type": item.question_type.value,
            "difficulty": item.difficulty.value,
            "scope": item.scope.value,
            "answerable": item.answerable,
            "cluster": clusters[item.id],
            "pool_chunk_length": "long" if lengths.get(item.id, 0) > median_len else "short",
            "arm": arm.name,
            "arm_role": arm.role,
            "strategy": arm.strategy,
            "budget": sel["budget"],
        }
        repeats = range(gen.repeats) if answers is not None else [0]
        for rep in repeats:
            metrics: dict[str, Metric] = dict(cm)
            metrics["retrieval_ms"] = m(pool.retrieval_ms, "pool loaded without retrieval timing")
            metrics["estimated_input_tokens"] = m(est_in)
            if answers is None:
                metrics |= answer_metrics(item, None, ctx, run.match)
                metrics |= {k: m(None, "answer generation not run") for k in JUDGE_METRICS}
                metrics["generation_ms"] = m(None, "answer generation not run")
                metrics["total_ms"] = m(_sum(pool.retrieval_ms, sel["optimizer_ms"]), "no retrieval timing")
                metrics["estimated_cost_usd"] = _cost(est_in, 0, gen.input_price_per_mtok, gen.output_price_per_mtok)
            else:
                akey = cell_key(sel["key"], rep)
                ans = answers.get(akey, {})
                text = ans.get("answer")
                metrics |= answer_metrics(item, text, ctx, run.match, ans.get("error"))
                if text is not None and item.answerable and is_abstention(text):
                    metrics |= abstained_judge_metrics()
                elif item.answerable and text is not None:
                    metrics |= judge_metrics(item, verdicts.get(akey, []))
                else:
                    reason = "unanswerable item" if not item.answerable else "no answer"
                    metrics |= {k: m(None, reason) for k in JUDGE_METRICS}
                metrics |= _human_metrics(human.get(akey))
                metrics["generation_ms"] = m(ans.get("generation_ms"), "no answer")
                metrics["total_ms"] = m(
                    _sum(pool.retrieval_ms, sel["optimizer_ms"], ans.get("generation_ms")), "missing timing"
                )
                metrics["input_tokens"] = m(ans.get("input_tokens"), "provider did not report usage")
                metrics["output_tokens"] = m(ans.get("output_tokens"), "provider did not report usage")
                metrics["estimated_cost_usd"] = _cost(
                    ans.get("input_tokens") or est_in,
                    ans.get("output_tokens") or 0,
                    gen.input_price_per_mtok,
                    gen.output_price_per_mtok,
                )
            rows.append(base | {"repeat": rep, "metrics": {k: v.as_dict() for k, v in metrics.items()}})
    art.write_jsonl(run.path("metrics.jsonl"), rows)
    write_metrics_csv(run.path("metrics.csv"), rows)
    return rows


def _human_metrics(scores: list[dict[str, int]] | None) -> dict[str, Metric]:
    out = {}
    for f in ("correctness", "faithfulness", "completeness"):
        vals = [(s[f] - 1) / 4 for s in scores or [] if f in s]
        out[f"human_{f}"] = m(sum(vals) / len(vals) if vals else None, "not rated manually")
    return out


def _mean_len(cands: list[Candidate]) -> float:
    return sum(c.token_count for c in cands) / len(cands) if cands else 0.0


def _sum(*xs: float | None) -> float | None:
    return None if any(x is None for x in xs) else float(sum(xs))  # type: ignore[arg-type]


def _cost(inp: float, out: float, pin: float, pout: float) -> Metric:
    if not pin and not pout:
        return m(None, "prices not configured")
    return m(inp / 1e6 * pin + out / 1e6 * pout)


def write_metrics_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    names = sorted({k for r in rows for k in r["metrics"]})
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([*META_COLUMNS, *names])
        for r in rows:
            vals = [r["metrics"][n]["value"] if n in r["metrics"] else None for n in names]
            w.writerow([r[c] for c in META_COLUMNS] + ["" if v is None else v for v in vals])


# ----------------------------------------------------------------------------- entry point
def execute(
    run: Run,
    collection_id: uuid.UUID | None = None,
    pools_from: Path | None = None,
) -> list[dict[str, Any]]:
    started = time.perf_counter()
    pools = ensure_pools(run, collection_id, pools_from)
    if not pools:
        raise RuntimeError("no candidate pools available - see errors.jsonl")
    selections = select_all(run, pools)
    answers = judgments = None
    if run.evaluation == "full":
        if not run.cfg.generation.enabled:
            raise ValueError("evaluation=full requires generation.enabled=true in the config")
        answers = asyncio.run(generate_all(run, pools, selections))
        if run.cfg.judge.enabled:
            judgments = asyncio.run(judge_all(run, pools, selections, answers))
    rows = evaluate(run, pools, selections, answers, judgments)
    run.manifest |= {
        "status": "completed",
        "finished_at": art.utcnow(),
        "wall_time_s": round(time.perf_counter() - started, 3),
        "peak_rss_mb": round(art.peak_rss_mb(), 1),
        "counts": {
            "items": len(run.items),
            "pools": len(pools),
            "selections": len(selections),
            "answers": len(answers or {}),
            "judgments": len(judgments or {}),
            "metric_rows": len(rows),
            "errors": sum(1 for _ in art.read_jsonl(run.path("errors.jsonl"))),
        },
    }
    if run.cfg.generation.enabled and run.cfg.judge.enabled and run.cfg.generation.model == run.cfg.judge.model:
        run.manifest.setdefault("warnings", []).append(
            "the judge model equals the generation model: self-preference bias is possible"
        )
    art.write_json(run.path("manifest.json"), run.manifest)
    return rows
