"""Figures (PNG + SVG) drawn from the stored statistics and metrics of a run.

matplotlib is an optional dependency (``uv sync --extra research``); without it plotting is skipped
with a clear message and nothing else is affected.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from experiments.lib import artifacts as art
from experiments.lib.analysis import load_table

# Okabe-Ito palette (colour-blind safe); the target arm always gets the first colour.
PALETTE = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#000000"]


def available() -> bool:
    try:
        import matplotlib  # noqa: F401
    except ImportError:
        return False
    return True


def _plt() -> Any:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "figure.dpi": 110,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.alpha": 0.3,
            "font.size": 9,
        }
    )
    return plt


def _save(fig: Any, out: Path, name: str) -> list[Path]:
    paths = [out / f"{name}.png", out / f"{name}.svg"]
    for p in paths:
        fig.savefig(p, bbox_inches="tight", metadata={"Date": None} if p.suffix == ".svg" else None)
    import matplotlib.pyplot as plt

    plt.close(fig)
    return paths


def make_plots(run_dir: Path) -> list[Path]:
    if not available():
        raise RuntimeError("matplotlib is not installed: uv sync --project backend --extra research")
    plt = _plt()
    stats = art.read_json(run_dir / "statistics.json")
    cfg = art.read_json(run_dir / "config.json")
    out = run_dir / "plots"
    out.mkdir(exist_ok=True)
    desc = {(d["arm"], d["budget"], d["metric"]): d for d in stats["descriptives"]}
    arms = [stats["target_arm"]] + [a["name"] for a in cfg["arms"] if a["name"] != stats["target_arm"]]
    main_arms = [stats["target_arm"], *stats["baselines"]]
    color = {a: PALETTE[i % len(PALETTE)] for i, a in enumerate(arms)}
    budgets = sorted(cfg["budgets"])
    primary = [p["name"] for p in stats["primary_metrics"]]
    mb = stats["main_budget"]
    written: list[Path] = []
    suffix = "  [DEMO DATA — not a result]" if stats["is_demo"] else ""

    def series(arm: str, metric: str) -> tuple[list[int], list[float], list[float], list[float]]:
        xs, ys, lo, hi = [], [], [], []
        for b in budgets:
            d = desc.get((arm, b, metric))
            if d and d["n"]:
                xs.append(b)
                ys.append(d["mean"])
                lo.append(d["mean"] - d["ci_low"])
                hi.append(d["ci_high"] - d["mean"])
        return xs, ys, lo, hi

    # 1. quality vs budget (one panel per primary metric) + redundancy vs budget
    for name, metrics in (("quality_vs_budget", primary), ("redundancy_vs_budget", ["redundancy"])):
        metrics = [mn for mn in metrics if any(k[2] == mn and v["n"] for k, v in desc.items())]
        if not metrics:
            continue
        fig, axes = plt.subplots(1, len(metrics), figsize=(3.6 * len(metrics), 3.2), squeeze=False)
        for ax, mn in zip(axes[0], metrics, strict=True):
            for a in main_arms:
                xs, ys, lo, hi = series(a, mn)
                if xs:
                    ax.errorbar(
                        xs,
                        ys,
                        yerr=[lo, hi],
                        marker="o",
                        ms=3,
                        capsize=2,
                        label=a,
                        color=color[a],
                        lw=2 if a == stats["target_arm"] else 1.2,
                    )
            ax.set_xscale("log", base=2)
            ax.set_xticks(budgets, [str(b) for b in budgets])
            ax.set_xlabel("token budget")
            ax.set_title(mn)
        axes[0][0].legend(fontsize=7, frameon=False)
        fig.suptitle(f"Mean with 95% CI{suffix}", fontsize=9)
        written += _save(fig, out, name)

    # 2. quality vs latency / cost at the main budget
    q = next((mn for mn in primary if any(k[2] == mn and v["n"] for k, v in desc.items())), None)
    for name, xm, xlabel in (
        ("quality_vs_latency", "total_ms", "mean total latency, ms (retrieval + selection + generation)"),
        ("quality_vs_cost", "estimated_cost_usd", "mean cost per question, USD"),
    ):
        raw_pts = [(a, desc.get((a, mb, xm)), desc.get((a, mb, q))) for a in arms] if q else []
        pts = [(a, x, y) for a, x, y in raw_pts if x is not None and y is not None and x["n"] and y["n"]]
        if not pts:
            continue
        fig, ax = plt.subplots(figsize=(4.6, 3.4))
        for a, x, y in pts:
            ax.scatter(x["mean"], y["mean"], color=color[a], s=30, zorder=3)
            ax.annotate(a, (x["mean"], y["mean"]), fontsize=7, xytext=(4, 3), textcoords="offset points")
        ax.set_xlabel(xlabel)
        ax.set_ylabel(q)
        ax.set_title(f"budget {mb}{suffix}", fontsize=9)
        written += _save(fig, out, name)

    # 3. ablation heatmap: mean difference (full - variant), oriented so positive = full better
    abl = stats["ablations"]
    variants = sorted({r["comparator"] for r in abl})
    ab_metrics = [mn for mn in primary if any(r["metric"] == mn and r["n"] for r in abl)]
    if variants and ab_metrics:
        import numpy as np

        grid = np.full((len(variants), len(ab_metrics)), np.nan)
        for r in abl:
            if r["metric"] in ab_metrics and r["mean_diff"] is not None:
                sign = 1 if r["direction"] == "higher" else -1
                grid[variants.index(r["comparator"]), ab_metrics.index(r["metric"])] = sign * r["mean_diff"]
        lim = np.nanmax(np.abs(grid)) if np.isfinite(grid).any() else 1.0
        fig, ax = plt.subplots(figsize=(1.4 * len(ab_metrics) + 2.5, 0.42 * len(variants) + 1.4))
        im = ax.imshow(grid, cmap="RdBu", vmin=-lim or -1, vmax=lim or 1, aspect="auto")
        ax.set_xticks(range(len(ab_metrics)), ab_metrics, rotation=30, ha="right")
        ax.set_yticks(range(len(variants)), variants)
        ax.grid(False)
        for (i, j), v in np.ndenumerate(grid):
            if np.isfinite(v):
                ax.text(
                    j,
                    i,
                    f"{v:+.3f}",
                    ha="center",
                    va="center",
                    fontsize=7,
                    color="white" if abs(v) > 0.6 * lim else "black",
                )
        fig.colorbar(im, ax=ax, label="full SA-BCRAG - variant (positive = component helps)")
        ax.set_title(f"Ablations at budget {mb}{suffix}", fontsize=9)
        written += _save(fig, out, "ablation_heatmap")

    # 4. paired difference distributions at the main budget
    rows = list(art.read_jsonl(run_dir / "metrics.jsonl"))
    t = load_table(rows)
    pm = [mn for mn in primary if t.values.get((stats["target_arm"], mb), {}).get(mn)]
    if pm and stats["baselines"]:
        fig, axes = plt.subplots(1, len(pm), figsize=(3.4 * len(pm), 3.2), squeeze=False)
        for ax, mn in zip(axes[0], pm, strict=True):
            ta = t.values[(stats["target_arm"], mb)][mn]
            data, labels = [], []
            for b in stats["baselines"]:
                tb = t.values.get((b, mb), {}).get(mn, {})
                common = sorted(set(ta) & set(tb))
                data.append([ta[i] - tb[i] for i in common])
                labels.append(b)
            ax.boxplot(data, tick_labels=labels, showmeans=True, widths=0.5)
            ax.axhline(0, color="#666", lw=0.8, ls="--")
            ax.set_title(f"{mn}: SA-BCRAG - baseline", fontsize=8)
            ax.tick_params(axis="x", rotation=20)
        fig.suptitle(f"Per-question paired differences, budget {mb}{suffix}", fontsize=9)
        written += _save(fig, out, "paired_differences")

    # 5. forest plot of the confirmatory mean differences with bootstrap CIs
    conf = [r for r in stats["confirmatory"] if r["n"] and r["mean_diff"] is not None]
    if conf:
        fig, ax = plt.subplots(figsize=(5.2, 0.32 * len(conf) + 1.2))
        for i, r in enumerate(conf):
            c = "#0072B2" if r["significant"] else "#888"
            ax.errorbar(
                r["mean_diff"],
                i,
                xerr=[[r["mean_diff"] - r["diff_ci_low"]], [r["diff_ci_high"] - r["mean_diff"]]],
                fmt="o",
                color=c,
                ms=4,
                capsize=2,
            )
        ax.axvline(0, color="#666", lw=0.8, ls="--")
        ax.set_yticks(range(len(conf)), [f"{r['metric']} vs {r['comparator']}" for r in conf], fontsize=7)
        ax.invert_yaxis()
        ax.set_xlabel("mean difference SA-BCRAG - baseline (95% CI); blue = significant after correction")
        ax.set_title(f"Confirmatory comparisons, budget {mb}{suffix}", fontsize=9)
        written += _save(fig, out, "primary_metric_cis")
    return written
