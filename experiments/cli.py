"""Command line: ``uv run --project backend python -m experiments <command> ...`` (from the repo root).

Commands
  schema            write the dataset JSON Schema
  validate-dataset  validate a dataset file and print its summary/warnings
  assign-splits     assign dev/test splits by document cluster (no paper in both splits)
  export-review     CSV sheet for human review of drafted items
  apply-review      mark reviewed items (ok), drop rejected ones, apply edits
  freeze-pools      retrieve once per question and store the candidate pools (needs the DB)
  run               main experiment (context-only or full with generation + judge)
  ablation          run with configs/ablation.json (dev split by default)
  sensitivity       run with configs/sensitivity-dev.json - dev split only
  reevaluate        recompute every metric from stored selections/answers/judgments (no LLM, no DB)
  rejudge           run the LLM judge again on stored answers
  analyze           statistics.json + plots + report.md
  report            regenerate report.md only
  compare-runs      descriptive/paired comparison of two runs
  export-manual     blinded CSV for manual answer evaluation
  import-manual     merge filled manual scores into the metrics
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import random
import sys
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

from experiments import REPO_ROOT

if TYPE_CHECKING:
    from experiments.lib.config import ExperimentConfig
    from experiments.lib.dataset import ResearchDataset
    from experiments.lib.runner import Run

EXP_DIR = REPO_ROOT / "experiments"
DEFAULT_OUTPUT = EXP_DIR / "results"


def _p(s: str) -> Path:
    return Path(s).expanduser().resolve()


def _print(obj: object) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


# ----------------------------------------------------------------------------- dataset
def cmd_schema(a: argparse.Namespace) -> int:
    from experiments.lib.dataset import json_schema

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(json_schema(), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {a.out}")
    return 0


def cmd_validate(a: argparse.Namespace) -> int:
    from experiments.lib.dataset import DatasetError, dataset_hash, load_dataset, summary, warnings_for

    try:
        ds = load_dataset(a.dataset)
    except DatasetError as e:
        print(f"INVALID: {e}", file=sys.stderr)
        return 2
    warns = warnings_for(ds)
    _print({"valid": True, "sha256": dataset_hash(a.dataset), **summary(ds), "warnings": warns})
    return 1 if (a.strict and warns) else 0


def cmd_assign_splits(a: argparse.Namespace) -> int:
    from experiments.lib.dataset import ResearchDataset, assign_splits

    raw = json.loads(a.dataset.read_text(encoding="utf-8"))
    out = assign_splits(raw, a.dev_ratio, a.seed)
    ResearchDataset.model_validate(out)
    a.out.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {a.out}")
    return 0


def cmd_export_review(a: argparse.Namespace) -> int:
    from experiments.lib.dataset import load_dataset
    from experiments.lib.review import export_review

    n = export_review(load_dataset(a.dataset), a.out)
    print(f"wrote {n} items to {a.out}: fill 'decision' with ok / drop, then run apply-review")
    return 0


def cmd_apply_review(a: argparse.Namespace) -> int:
    from experiments.lib.review import apply_review

    raw = json.loads(a.dataset.read_text(encoding="utf-8"))
    out, counts = apply_review(raw, a.sheet, a.reviewer)
    target = a.out or a.dataset
    target.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{counts} -> {target}")
    return 0


# ----------------------------------------------------------------------------- running
def _load(a: argparse.Namespace, default_config: Path | None = None) -> tuple[ExperimentConfig, ResearchDataset]:
    from experiments.lib.config import load_config
    from experiments.lib.dataset import load_dataset

    cfg_path = a.config or default_config
    if cfg_path is None:
        raise SystemExit("--config is required")
    overrides = {"seed": a.seed, "pool_size": getattr(a, "pool_size", None)}
    if getattr(a, "budgets", None):
        overrides["budgets"] = a.budgets
    return load_config(cfg_path, overrides), load_dataset(a.dataset)


def _guard_split(cfg: ExperimentConfig, split: str, exploratory: bool) -> None:
    tuning = [x.name for x in cfg.arms if x.role == "sensitivity"]
    if split == "test" and tuning and not exploratory:
        raise SystemExit(
            f"refusing to run sensitivity arms {tuning} on the test split: parameters must be explored on dev "
            "only. Pass --exploratory to override (the report will mark it)."
        )


def _check_llm(cfg: ExperimentConfig, evaluation: str) -> None:
    if evaluation != "full":
        return
    from experiments.lib.llm import MissingCredentialsError, make_provider

    if not cfg.generation.enabled:
        raise SystemExit("--evaluation full needs generation.enabled=true in the config")
    try:
        make_provider(cfg.generation, "generation")
        if cfg.judge.enabled:
            make_provider(cfg.judge, "judge")
    except MissingCredentialsError as e:
        raise SystemExit(f"error: {e}") from None


def _run(a: argparse.Namespace, default_config: Path | None = None) -> int:
    from experiments.lib import runner

    cfg, ds = _load(a, default_config)
    _guard_split(cfg, a.split, a.exploratory)
    _check_llm(cfg, a.evaluation)
    run = runner.open_run(cfg, ds, a.dataset, a.split, a.evaluation, a.output, a.resume)
    if a.exploratory:
        run.manifest.setdefault("warnings", []).append("run with --exploratory: tuning arms evaluated on test")
    print(f"run directory: {run.dir}")
    try:
        runner.execute(run, a.collection, a.pools)
    except KeyboardInterrupt:
        run.manifest["status"] = "interrupted"
        from experiments.lib import artifacts as art

        art.write_json(run.path("manifest.json"), run.manifest)
        print(f"interrupted - resume with: --resume {run.dir}", file=sys.stderr)
        return 130
    if not a.no_analyze:
        _analyze(run.dir, None, None)
    print(f"done: {run.dir}")
    return 0


def cmd_run(a: argparse.Namespace) -> int:
    return _run(a)


def cmd_ablation(a: argparse.Namespace) -> int:
    return _run(a, EXP_DIR / "configs" / "ablation.json")


def cmd_sensitivity(a: argparse.Namespace) -> int:
    if a.split != "dev" and not a.exploratory:
        raise SystemExit("sensitivity analysis is run on the dev split only (use --exploratory to override)")
    return _run(a, EXP_DIR / "configs" / "sensitivity-dev.json")


def cmd_freeze(a: argparse.Namespace) -> int:
    from experiments.lib import artifacts as art
    from experiments.lib import runner

    cfg, ds = _load(a)
    run = runner.open_run(cfg, ds, a.dataset, a.split, "context", a.output)
    pools = runner.ensure_pools(run, a.collection, None)
    run.manifest["status"] = "pools_frozen"
    art.write_json(run.path("manifest.json"), run.manifest)
    print(f"froze {len(pools)} pools -> {run.path('candidates.jsonl')}")
    return 0 if pools else 1


def _reopen(run_dir: Path) -> Run:
    from experiments.lib import artifacts as art
    from experiments.lib import runner
    from experiments.lib.config import ExperimentConfig
    from experiments.lib.dataset import dataset_hash, load_dataset

    manifest = art.read_json(run_dir / "manifest.json")
    cfg = ExperimentConfig.model_validate(art.read_json(run_dir / "config.json"))
    dpath = Path(manifest["dataset"]["path"])
    if dataset_hash(dpath) != manifest["dataset"]["sha256"]:
        raise SystemExit(f"dataset {dpath} changed since the run (hash mismatch)")
    ds = load_dataset(dpath)
    items = sorted(ds.items_for(manifest["split"]), key=lambda it: it.id)
    return runner.Run(cfg, ds, items, run_dir, manifest["split"], manifest["evaluation"], dpath, manifest)


def _stored(run: Run) -> tuple[Any, Any, Any, Any]:
    from experiments.lib import artifacts as art
    from experiments.lib import runner

    pools = runner.load_pools(run.path("candidates.jsonl"))
    sels = {r["key"]: r for r in art.read_jsonl(run.path("selections.jsonl"))}
    answers = judgments = None
    if run.path("answers.jsonl").exists():
        answers = {}
        for r in art.read_jsonl(run.path("answers.jsonl")):
            answers[r["key"]] = r
    if run.path("judgments.jsonl").exists():
        judgments = {r["key"]: r for r in art.read_jsonl(run.path("judgments.jsonl"))}
    return pools, sels, answers, judgments


def cmd_reevaluate(a: argparse.Namespace) -> int:
    from experiments.lib import runner

    run = _reopen(a.run_dir)
    pools, sels, answers, judgments = _stored(run)
    rows = runner.evaluate(run, pools, sels, answers, judgments)
    print(f"recomputed {len(rows)} metric rows (no LLM calls)")
    if not a.no_analyze:
        _analyze(run.dir, None, None)
    return 0


def cmd_rejudge(a: argparse.Namespace) -> int:
    from experiments.lib import runner

    run = _reopen(a.run_dir)
    if not run.cfg.judge.enabled:
        raise SystemExit("judge.enabled is false in this run's config")
    _check_llm(run.cfg, "full")
    pools, sels, answers, _ = _stored(run)
    if not answers:
        raise SystemExit("this run has no stored answers")
    if a.fresh and run.path("judgments.jsonl").exists():
        run.path("judgments.jsonl").rename(run.path(f"judgments.{uuid.uuid4().hex[:6]}.bak.jsonl"))
    judgments = asyncio.run(runner.judge_all(run, pools, sels, answers))
    runner.evaluate(run, pools, sels, answers, judgments)
    _analyze(run.dir, None, None)
    return 0


# ----------------------------------------------------------------------------- analysis
def _analyze(run_dir: Path, alpha: float | None, correction: str | None) -> None:
    from experiments.lib import plots
    from experiments.lib.analysis import analyze
    from experiments.lib.report import write_report

    stats = analyze(run_dir, alpha, correction)
    if plots.available():
        written = plots.make_plots(run_dir)
        print(f"plots: {len(written)} files in {run_dir / 'plots'}")
    else:
        print("plots skipped: matplotlib not installed (uv sync --project backend --extra research)")
    path = write_report(run_dir)
    print(f"report: {path}")
    for base, d in stats["decision"].items():
        flag = (
            "" if d["admissible_for_claims"] else "  [not admissible: " + "; ".join(d["not_admissible_because"]) + "]"
        )
        print(f"  vs {base}: {d['verdict']}{flag}")


def cmd_analyze(a: argparse.Namespace) -> int:
    _analyze(a.run_dir, a.alpha, a.correction)
    return 0


def cmd_report(a: argparse.Namespace) -> int:
    from experiments.lib.report import write_report

    print(write_report(a.run_dir))
    return 0


def cmd_compare_runs(a: argparse.Namespace) -> int:
    from experiments.lib.analysis import compare_runs

    res = compare_runs(a.run_a, a.run_b, a.metrics)
    if a.out:
        a.out.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
        print(f"wrote {a.out}")
    else:
        _print(res)
    return 0


# ----------------------------------------------------------------------------- manual evaluation
MANUAL_FIELDS = [
    "blind_id",
    "question",
    "reference_answer",
    "answer",
    "correctness_1_5",
    "faithfulness_1_5",
    "completeness_1_5",
    "comment",
]


def cmd_export_manual(a: argparse.Namespace) -> int:
    from experiments.lib import artifacts as art
    from experiments.lib.metrics import is_abstention

    run = _reopen(a.run_dir)
    _, sels, answers, _ = _stored(run)
    if not answers:
        raise SystemExit("this run has no stored answers")
    items = {it.id: it for it in run.items}
    rows = [
        (k, v)
        for k, v in answers.items()
        if v.get("answer") and not is_abstention(v["answer"]) and items[sels[v["selection_key"]]["item_id"]].answerable
    ]
    rng = random.Random(run.cfg.seed + 2)
    rng.shuffle(rows)
    rows = rows[: a.sample] if a.sample else rows
    key = {}
    with a.out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANUAL_FIELDS)
        w.writeheader()
        for i, (akey, ans) in enumerate(rows):
            bid = f"M{i:04d}"
            key[bid] = akey
            item = items[sels[ans["selection_key"]]["item_id"]]
            w.writerow(
                {
                    "blind_id": bid,
                    "question": item.question,
                    "reference_answer": item.reference_answer,
                    "answer": ans["answer"],
                }
            )
    art.write_json(run.path("manual-key.json"), key)  # mapping stays with the run, not with the rater
    print(f"wrote {len(rows)} blinded rows to {a.out}; key saved in {run.path('manual-key.json')}")
    return 0


def cmd_import_manual(a: argparse.Namespace) -> int:
    from experiments.lib import artifacts as art

    run = _reopen(a.run_dir)
    key = art.read_json(run.path("manual-key.json"))
    out = []
    with a.csv.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["blind_id"] not in key:
                raise SystemExit(f"unknown blind_id {r['blind_id']}")
            scores = {}
            for fld in ("correctness", "faithfulness", "completeness"):
                v = (r.get(f"{fld}_1_5") or "").strip()
                if v:
                    if v not in {"1", "2", "3", "4", "5"}:
                        raise SystemExit(f"{r['blind_id']}: {fld} must be 1-5, got {v!r}")
                    scores[fld] = int(v)
            if scores:
                out.append(
                    {
                        "answer_key": key[r["blind_id"]],
                        "rater": a.rater,
                        "scores": scores,
                        "comment": r.get("comment", ""),
                    }
                )
    with art.JsonlWriter(run.path("human_scores.jsonl")) as w:
        for rec in out:
            w.write(rec)
    print(f"imported {len(out)} rated answers; run `reevaluate {run.dir}` to merge them into the metrics")
    return 0


# ----------------------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m experiments", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("schema")
    s.add_argument("--out", type=_p, default=EXP_DIR / "datasets" / "schema" / "research-dataset.schema.json")
    s.set_defaults(fn=cmd_schema)

    s = sub.add_parser("validate-dataset")
    s.add_argument("dataset", type=_p)
    s.add_argument("--strict", action="store_true", help="exit 1 when there are warnings")
    s.set_defaults(fn=cmd_validate)

    s = sub.add_parser("assign-splits")
    s.add_argument("dataset", type=_p)
    s.add_argument("--out", type=_p, required=True)
    s.add_argument("--dev-ratio", type=float, default=0.3)
    s.add_argument("--seed", type=int, default=42)
    s.set_defaults(fn=cmd_assign_splits)

    s = sub.add_parser("export-review", help="CSV sheet for human review of a drafted dataset")
    s.add_argument("dataset", type=_p)
    s.add_argument("--out", type=_p, required=True)
    s.set_defaults(fn=cmd_export_review)

    s = sub.add_parser("apply-review", help="apply ok/drop decisions and edits from a review sheet")
    s.add_argument("dataset", type=_p)
    s.add_argument("sheet", type=_p)
    s.add_argument("--reviewer", required=True, help="reviewer pseudonym (no personal data)")
    s.add_argument("--out", type=_p, help="write to a new file instead of updating the dataset in place")
    s.set_defaults(fn=cmd_apply_review)

    def run_args(s: argparse.ArgumentParser, config_required: bool, split: str) -> None:
        s.add_argument("--config", type=_p, required=config_required)
        s.add_argument("--dataset", type=_p, required=True)
        s.add_argument("--split", choices=["dev", "test"], default=split)
        s.add_argument("--evaluation", choices=["context", "full"], default="context")
        s.add_argument("--collection", type=uuid.UUID, help="restrict corpus resolution to one collection")
        s.add_argument("--pools", type=_p, help="reuse frozen pools (candidates.jsonl) instead of retrieving")
        s.add_argument("--output", type=_p, default=DEFAULT_OUTPUT)
        s.add_argument("--resume", type=_p, help="continue an interrupted run directory")
        s.add_argument("--seed", type=int)
        s.add_argument("--budgets", type=int, nargs="+")
        s.add_argument("--exploratory", action="store_true")
        s.add_argument("--no-analyze", action="store_true")

    s = sub.add_parser("run")
    run_args(s, True, "test")
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("ablation")
    run_args(s, False, "dev")
    s.set_defaults(fn=cmd_ablation)
    s = sub.add_parser("sensitivity")
    run_args(s, False, "dev")
    s.set_defaults(fn=cmd_sensitivity)

    s = sub.add_parser("freeze-pools")
    s.add_argument("--config", type=_p, required=True)
    s.add_argument("--dataset", type=_p, required=True)
    s.add_argument("--split", choices=["dev", "test"], required=True)
    s.add_argument("--collection", type=uuid.UUID)
    s.add_argument("--output", type=_p, default=DEFAULT_OUTPUT)
    s.add_argument("--seed", type=int)
    s.add_argument("--pool-size", type=int)
    s.set_defaults(fn=cmd_freeze)

    s = sub.add_parser("reevaluate")
    s.add_argument("run_dir", type=_p)
    s.add_argument("--no-analyze", action="store_true")
    s.set_defaults(fn=cmd_reevaluate)

    s = sub.add_parser("rejudge")
    s.add_argument("run_dir", type=_p)
    s.add_argument("--fresh", action="store_true", help="move existing judgments aside and judge everything again")
    s.set_defaults(fn=cmd_rejudge)

    s = sub.add_parser("analyze")
    s.add_argument("run_dir", type=_p)
    s.add_argument("--alpha", type=float)
    s.add_argument("--correction", choices=["holm", "none"])
    s.set_defaults(fn=cmd_analyze)

    s = sub.add_parser("report")
    s.add_argument("run_dir", type=_p)
    s.set_defaults(fn=cmd_report)

    s = sub.add_parser("compare-runs")
    s.add_argument("run_a", type=_p)
    s.add_argument("run_b", type=_p)
    s.add_argument("--metrics", nargs="+")
    s.add_argument("--out", type=_p)
    s.set_defaults(fn=cmd_compare_runs)

    s = sub.add_parser("export-manual")
    s.add_argument("run_dir", type=_p)
    s.add_argument("--out", type=_p, required=True)
    s.add_argument("--sample", type=int, help="random sample size (seeded)")
    s.set_defaults(fn=cmd_export_manual)

    s = sub.add_parser("import-manual")
    s.add_argument("run_dir", type=_p)
    s.add_argument("csv", type=_p)
    s.add_argument("--rater", required=True, help="rater pseudonym (no personal data)")
    s.set_defaults(fn=cmd_import_manual)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.fn(args) or 0)
