#!/usr/bin/env python3
"""Paired statistical comparison of strategies from an exported run (results.csv).

Applies a Wilcoxon signed-rank test per (budget, metric) between a target strategy and each
baseline over the per-query values, with Holm-Bonferroni correction. Requires scipy (installed in
the backend environment: `cd backend && uv run python ../experiments/analyze_results.py <dir>`).
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path

from scipy.stats import wilcoxon


def holm(pvals: list[float]) -> list[float]:
    order = sorted(range(len(pvals)), key=lambda i: pvals[i])
    adjusted = [0.0] * len(pvals)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pvals) - rank) * pvals[i]))
        adjusted[i] = running
    return adjusted


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--target", default="sa_bcrag")
    ap.add_argument("--metrics", nargs="+", default=["redundancy", "pool_coverage", "evidence_recall"])
    args = ap.parse_args()

    data: dict[tuple[str, int, str], dict[int, float]] = defaultdict(dict)
    with (args.run_dir / "results.csv").open() as f:
        for row in csv.DictReader(f):
            for m in args.metrics:
                if row.get(m):
                    data[(row["strategy"], int(row["budget"]), m)][int(row["query_index"])] = float(row[m])

    tests = []
    for (strategy, budget, m), values in data.items():
        if strategy == args.target:
            continue
        target = data.get((args.target, budget, m), {})
        common = sorted(set(values) & set(target))
        if len(common) < 5:
            continue
        a, b = [target[q] for q in common], [values[q] for q in common]
        if all(x == y for x, y in zip(a, b, strict=True)):
            continue
        p = wilcoxon(a, b).pvalue
        tests.append((m, budget, strategy, len(common), sum(a) / len(a), sum(b) / len(b), p))
    if not tests:
        print("Not enough paired, non-identical observations (need >= 5 queries per cell).")
        return
    for t, p_adj in zip(tests, holm([t[-1] for t in tests]), strict=True):
        m, budget, strategy, n, ma, mb, p = t
        print(
            f"{m:>16} B={budget:>5} {args.target} vs {strategy:<15} n={n:<3} "
            f"mean {ma:.3f} vs {mb:.3f}  p={p:.4f}  p_holm={p_adj:.4f}"
        )


if __name__ == "__main__":
    main()
