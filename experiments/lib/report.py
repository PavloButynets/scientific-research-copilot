"""Markdown report generated only from stored artifacts (statistics.json, manifest.json, ...)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from experiments.lib import artifacts as art

VERDICT_TEXT = {
    "supported": "hypothesis supported at the pre-registered budget (significant after correction)",
    "contradicted": "evidence against the hypothesis: SA-BCRAG is significantly worse",
    "mixed": "mixed: significantly better on some primary metrics and worse on others",
    "insufficient_evidence": "insufficient evidence to reject H0 (no significant difference)",
}
EFFICIENCY = [
    "context_tokens",
    "budget_utilization",
    "optimizer_ms",
    "retrieval_ms",
    "generation_ms",
    "total_ms",
    "estimated_input_tokens",
    "input_tokens",
    "output_tokens",
    "estimated_cost_usd",
]


def fmt(v: Any, digits: int = 3) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if v != 0 and (abs(v) < 10**-digits or abs(v) >= 1e5):
            return f"{v:.2e}"
        return f"{v:.{digits}f}"
    return str(v)


def _table(header: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(fmt(c) if not isinstance(c, str) else c for c in r) + " |" for r in rows]
    return "\n".join(lines)


def _desc_index(stats: dict[str, Any]) -> dict[tuple[str, int, str], dict[str, Any]]:
    return {(d["arm"], d["budget"], d["metric"]): d for d in stats["descriptives"]}


def _mean_cell(d: dict[str, Any] | None) -> str:
    if not d or d["n"] == 0:
        reasons = ", ".join(sorted((d or {}).get("unavailable", {}))) or "no data"
        return f"unavailable ({reasons})"
    return f"{fmt(d['mean'])} ± {fmt(d['std'])} [{fmt(d['ci_low'])}, {fmt(d['ci_high'])}] (n={d['n']})"


def _tests(rows: list[dict[str, Any]], with_budget: bool = False) -> str:
    header = [
        "metric",
        "vs",
        *(["budget"] if with_budget else []),
        "n",
        "mean Δ (SA-B)",
        "95% CI Δ",
        "W/T/L",
        "test",
        "p",
        "p adj.",
        "effect",
        "sig.",
    ]
    body = []
    for r in rows:
        body.append(
            [
                r["metric"] + (" †" if r.get("objective_aligned") else ""),
                r["comparator"],
                *([r["budget"]] if with_budget else []),
                r["n"],
                r["mean_diff"],
                f"[{fmt(r['diff_ci_low'])}, {fmt(r['diff_ci_high'])}]",
                f"{r['wins']}/{r['ties']}/{r['losses']}",
                r["test"],
                r["p_value"],
                r["p_adjusted"],
                f"{fmt(r['effect_size'])} ({r['effect_size_name']})" if r["effect_size"] is not None else "—",
                r["significant"],
            ]
        )
    return _table(header, body) if body else "_no comparisons_"


def build_report(run_dir: Path) -> str:
    manifest = art.read_json(run_dir / "manifest.json")
    cfg = art.read_json(run_dir / "config.json")
    stats = art.read_json(run_dir / "statistics.json")
    ds_summary = art.read_json(run_dir / "dataset-summary.json")
    errors = list(art.read_jsonl(run_dir / "errors.jsonl"))
    idx = _desc_index(stats)
    arms = [a["name"] for a in cfg["arms"]]
    mb = stats["main_budget"]
    out: list[str] = []
    w = out.append

    w(f"# Experiment report — `{manifest.get('name')}`\n")
    w(
        "> Generated automatically from the run artifacts. Every number below is read from "
        "`metrics.jsonl`/`statistics.json` of this run; nothing was entered by hand.\n"
    )
    banners = []
    if stats["is_demo"]:
        banners.append(
            "**DEMO DATASET** — synthetic questions for exercising the pipeline. These numbers are "
            "**not** research results and must not be reported as such."
        )
    if stats["split"] != "test":
        banners.append(
            f"Split `{stats['split']}`: development data (tuning/exploration). The confirmatory "
            "analysis must be run on the held-out `test` split."
        )
    if stats["evaluation"] == "context":
        banners.append("Context-only evaluation: answer, citation and judge metrics were not computed (no LLM).")
    for b in banners + [f"Warning: {x}" for x in stats.get("warnings", [])]:
        w(f"> ⚠️ {b}\n")

    w("## Run\n")
    git = manifest.get("git", {})
    ds = manifest.get("dataset", {})
    w(
        _table(
            ["field", "value"],
            [
                ["run id", f"`{manifest.get('run_id')}`"],
                ["started / finished", f"{manifest.get('created_at')} / {manifest.get('finished_at', '—')}"],
                ["git commit", f"`{git.get('commit')}`" + (" (dirty working tree)" if git.get("dirty") else "")],
                [
                    "dataset",
                    f"{ds.get('name')} v{ds.get('version')} (`{(ds.get('sha256') or '')[:12]}`), "
                    f"split `{stats['split']}`",
                ],
                ["questions / clusters", f"{stats['n_items']} / {stats['n_clusters']}"],
                ["config hash", f"`{manifest.get('config_sha256', '')[:12]}`"],
                ["seed", str(manifest.get("seed"))],
                ["evaluation", str(stats["evaluation"])],
                ["budgets (main)", f"{cfg['budgets']} (main: {mb})"],
                ["pool size", str(cfg["pool_size"])],
                ["embedding model", str(manifest.get("environment", {}).get("settings", {}).get("embedding_model"))],
                [
                    "generation model",
                    fmt(
                        (manifest.get("models") or {}).get("generation", {})
                        and manifest["models"]["generation"].get("model")
                    ),
                ],
                [
                    "judge model",
                    fmt((manifest.get("models") or {}).get("judge", {}) and manifest["models"]["judge"].get("model")),
                ],
                ["errors logged", str(len(errors))],
            ],
        )
    )
    w("")

    w("## Hypothesis and decision rule\n")
    w(
        f"H1: at equal candidate pools and token budgets, `{stats['target_arm']}` yields better context/answers "
        f"than each baseline ({', '.join(stats['baselines'])}). H0: no difference. Confirmatory family: primary "
        f"metrics x baselines at budget {mb}, two-sided paired tests (Wilcoxon signed-rank; exact McNemar for "
        f"binary metrics), {stats['correction']} correction, alpha = {stats['alpha']}. "
        "A baseline comparison counts as *supported* only if SA-BCRAG is significantly better on at least one "
        "primary metric that is not objective-aligned (†) and significantly worse on none.\n"
    )
    w(
        "Primary metrics: "
        + ", ".join(
            f"`{p['name']}` ({'↑' if p['direction'] == 'higher' else '↓'}{', †' if p['objective_aligned'] else ''})"
            for p in stats["primary_metrics"]
        )
        + "\n"
    )
    w(
        "† objective-aligned: SA-BCRAG optimizes (a proxy of) this quantity directly, so a difference is a "
        "manipulation check rather than independent evidence.\n"
    )

    w("## Decision\n")
    rows = []
    for base, d in stats["decision"].items():
        rows.append(
            [
                base,
                VERDICT_TEXT[d["verdict"]],
                ", ".join(d["better_on"]) or "—",
                ", ".join(d["worse_on"]) or "—",
                d["min_pairs"],
                "yes" if d["admissible_for_claims"] else "no — " + "; ".join(d["not_admissible_because"]),
            ]
        )
    w(_table(["baseline", "outcome", "better on", "worse on", "n", "admissible for claims"], rows))
    w(
        "\nWording rule: results may say *hypothesis supported* or *insufficient evidence to reject H0*; they never "
        "*prove* the hypothesis.\n"
    )

    w(f"## Primary metrics at the main budget ({mb})\n")
    w(
        "mean ± std [95% CI of the mean"
        + (", cluster bootstrap by document" if stats["cluster_bootstrap"] else "")
        + "] (n)\n"
    )
    w(
        _table(
            ["arm", *[p["name"] for p in stats["primary_metrics"]]],
            [[a, *[_mean_cell(idx.get((a, mb, p["name"]))) for p in stats["primary_metrics"]]] for a in arms],
        )
    )
    w("")
    w("## Confirmatory tests\n")
    w(_tests(stats["confirmatory"]))
    w(
        "\nΔ is oriented as raw SA-BCRAG minus baseline; W/T/L count questions where SA-BCRAG is better/tied/worse "
        "according to the metric direction. Effect: matched-pairs rank-biserial correlation (Wilcoxon) or log "
        "discordant odds ratio (McNemar), positive = SA-BCRAG better.\n"
    )

    w("## Exploratory analyses (not used for the decision)\n")
    w("### Other budgets\n")
    w(_tests(stats["exploratory_budgets"], with_budget=True))
    w("\n### Secondary metrics at the main budget\n")
    w(_tests(stats["exploratory_secondary"]))
    w("\n### Ablations and sensitivity variants (target vs variant)\n")
    w("Positive Δ / wins mean the *full* SA-BCRAG beats the variant, i.e. the removed component helps.\n")
    w(_tests(stats["ablations"]))
    w("\n### Subgroups (uncorrected)\n")
    sub_rows = [
        [
            s["subgroup"],
            s["level"],
            s["metric"],
            s["comparator"],
            s["n"],
            s["mean_diff"],
            f"{s['wins']}/{s['ties']}/{s['losses']}",
            s["p_value"],
        ]
        for s in stats["subgroups"]
        if s["n"]
    ]
    w(
        _table(["subgroup", "level", "metric", "vs", "n", "mean Δ", "W/T/L", "p (unadj.)"], sub_rows)
        if sub_rows
        else "_none_"
    )

    w(f"\n## Efficiency at the main budget ({mb})\n")
    eff_names = [n for n in EFFICIENCY if any(k[2] == n for k in idx)]
    w(
        _table(
            ["arm", *eff_names], [[a, *[fmt((idx.get((a, mb, n)) or {}).get("mean")) for n in eff_names]] for a in arms]
        )
    )

    w("\n## All metrics by arm and budget (means)\n")
    metrics = sorted({k[2] for k in idx})
    budgets = sorted({k[1] for k in idx})
    for bud in budgets:
        w(f"\n### Budget {bud}\n")
        w(
            _table(
                ["metric", *arms],
                [[mn, *[fmt((idx.get((a, bud, mn)) or {}).get("mean")) for a in arms]] for mn in metrics],
            )
        )

    unavailable = sorted({(d["metric"], r) for d in stats["descriptives"] for r in d.get("unavailable", {})})
    w("\n## Unavailable metrics\n")
    w(_table(["metric", "reason"], [[a, b] for a, b in unavailable]) if unavailable else "_none_")

    w("\n## Power\n")
    p = stats["power"]
    w(
        _table(
            ["assumed d_z", "pairs needed for power 0.8"],
            [[k, v] for k, v in p["required_pairs_for_power_0.8"].items()],
        )
    )
    w("")
    w(
        _table(
            ["metric", "vs", "n", "observed d_z", "power at d_z=0.3"],
            [
                [r["metric"], r["comparator"], r["n"], r["observed_dz"], r["power_at_dz_0.3"]]
                for r in p["per_comparison"]
            ],
        )
    )
    w(f"\n_{p['method']}. {p['caution']}._\n")
    if stats.get("judge_stability"):
        w("## Judge stability\n")
        w("```json\n" + __import__("json").dumps(stats["judge_stability"], indent=2) + "\n```\n")

    w("## Dataset\n")
    w(
        _table(
            ["field", "value"],
            [
                [k, fmt(v) if not isinstance(v, dict | list) else f"`{v}`"]
                for k, v in ds_summary.items()
                if k != "warnings"
            ],
        )
    )
    if ds_summary.get("warnings"):
        w("\nDataset warnings:\n")
        for x in ds_summary["warnings"]:
            w(f"- {x}")

    w("\n## Threats to validity\n")
    for t in THREATS:
        w(f"- {t}")
    if errors:
        w("\n## Errors\n")
        w(
            _table(
                ["stage", "type", "error"],
                [[e.get("stage"), e.get("type"), str(e.get("error"))[:160]] for e in errors[:50]],
            )
        )
        if len(errors) > 50:
            w(f"\n… {len(errors) - 50} more in `errors.jsonl`.")

    plots = sorted((run_dir / "plots").glob("*.png")) if (run_dir / "plots").exists() else []
    if plots:
        w("\n## Plots\n")
        for pth in plots:
            w(f"![{pth.stem}](plots/{pth.name})")
    w("\n## Reproduce\n")
    w(
        "```bash\n# from the repository root, after checking out the recorded commit\n"
        f"uv run --project backend python -m experiments analyze {run_dir}\n"
        f"uv run --project backend python -m experiments report {run_dir}\n```\n"
    )
    return "\n".join(out) + "\n"


THREATS = [
    "Gold evidence is matched to chunks by quote containment (content-term overlap ≥ threshold, same document, "
    "page within tolerance); chunks that paraphrase the evidence are not counted.",
    "Redundancy and pool coverage use the same similarity SA-BCRAG optimizes; they are manipulation checks (†).",
    "Several questions per paper are correlated; CIs use a cluster bootstrap over document clusters, but the "
    "Wilcoxon test itself treats questions as independent.",
    "The dataset is small and annotated by the system's author; annotation bias favouring any strategy cannot be "
    "excluded without independent annotators.",
    "LLM-judge scores depend on the judge model and prompt; repeats measure stability, not validity. Manual "
    "evaluation of a sample is recommended.",
    "Results hold for one embedding model, chunking configuration and corpus; generalization is not tested.",
    "SA-BCRAG weights were set before the test split was evaluated; any tuning must use the dev split only.",
]


def write_report(run_dir: Path) -> Path:
    path = run_dir / "report.md"
    path.write_text(build_report(run_dir), encoding="utf-8")
    return path
