#!/usr/bin/env python3
"""Run a context-optimization experiment against a running Scientific Research Copilot API.

Creates an experiment from a dataset file, starts a run, waits for completion and exports the raw
per-cell results and the summary to experiments/results/<timestamp>_<name>/. Nothing is computed
locally: every number in the export comes from the API's persisted ExperimentResult rows.

Usage:
    python experiments/run_experiment.py --collection <uuid> \
        --dataset experiments/datasets/example_dataset.json \
        --strategies top_k budgeted_top_k mmr sa_bcrag --budgets 250 500 1000 2000

Requires only the Python standard library.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def call(api: str, method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{api}{path}", data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"{method} {path} failed: HTTP {exc.code} {exc.read().decode()[:500]}") from exc


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="http://localhost:8000/api/v1")
    ap.add_argument("--collection", required=True, help="research collection id")
    ap.add_argument("--dataset", type=Path, required=True)
    ap.add_argument("--name", default=None)
    ap.add_argument("--strategies", nargs="+", default=["top_k", "budgeted_top_k", "mmr", "sa_bcrag"])
    ap.add_argument("--budgets", nargs="+", type=int, default=[250, 500, 1000, 2000])
    ap.add_argument("--params", type=json.loads, default={}, help='JSON, e.g. \'{"sa_bcrag": {"gamma": 0}}\'')
    ap.add_argument("--generate-answers", action="store_true", help="requires a configured LLM")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    spec = json.loads(args.dataset.read_text())
    items = [
        {k: v for k, v in it.items() if k in ("query", "reference_answer", "relevant_chunk_ids")}
        for it in spec["items"]
    ]
    name = args.name or spec.get("name") or args.dataset.stem
    exp = call(
        args.api,
        "POST",
        "/experiments",
        {
            "name": name,
            "description": f"dataset={args.dataset.name}",
            "collection_id": args.collection,
            "strategies": args.strategies,
            "budgets": args.budgets,
            "strategy_params": args.params,
            "dataset": items,
            "generate_answers": args.generate_answers,
            "seed": args.seed,
        },
    )
    run = call(args.api, "POST", f"/experiments/{exp['id']}/runs")
    print(f"experiment {exp['id']} run {run['id']} queued")
    while True:
        detail = call(args.api, "GET", f"/experiments/runs/{run['id']}")
        if detail["status"] in ("completed", "failed"):
            break
        time.sleep(2)
    if detail["status"] == "failed":
        raise SystemExit(f"run failed: {detail['error_message']}")

    out = ROOT / "results" / f"{datetime.now():%Y%m%d_%H%M%S}_{name.replace(' ', '_')[:40]}"
    out.mkdir(parents=True)
    (out / "run.json").write_text(json.dumps(detail, indent=2))
    (out / "experiment.json").write_text(json.dumps(exp, indent=2))
    metric_names = sorted({m for r in detail["results"] for m in r["metrics"]})
    with (out / "results.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["query_index", "strategy", "budget", "context_tokens", *metric_names])
        for r in detail["results"]:
            w.writerow(
                [
                    r["query_index"],
                    r["strategy"],
                    r["budget"],
                    r["context_tokens"],
                    *[r["metrics"][m]["value"] if r["metrics"][m]["available"] else "" for m in metric_names],
                ]
            )
    print(f"exported {len(detail['results'])} cells to {out}")
    for row in detail["summary"]["rows"]:
        m = row["metrics"]
        print(
            f"{row['strategy']:>15} B={row['budget']:>5}  tokens={m['context_tokens']['mean']:.0f}  "
            f"redundancy={m['redundancy']['mean']:.3f}  pool_coverage={m['pool_coverage']['mean']:.3f}"
        )
    if detail["summary"]["unavailable_metrics"]:
        print("unavailable:", ", ".join(detail["summary"]["unavailable_metrics"]))


if __name__ == "__main__":
    main()
