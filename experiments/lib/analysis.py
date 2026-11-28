"""Statistical analysis of a run directory (reads ``metrics.jsonl``, writes ``statistics.json``).

Families of hypotheses (each corrected separately with Holm):

* ``confirmatory`` - target arm vs every *baseline* arm, every *primary* metric, at the pre-registered
  ``main_budget``. Only this family feeds the decision on the hypothesis.
* ``exploratory_budgets`` - the same comparisons at the other budgets.
* ``exploratory_secondary`` - secondary metrics at the main budget.
* ``ablations`` - the target arm vs each ablation/sensitivity arm (primary metrics, main budget).
* ``subgroups`` - per question type / scope / chunk length; uncorrected and descriptive only.

Pairs are formed per question; a question enters a comparison only if both arms have the metric
(unavailable values are never imputed). With answer repeats, values are averaged per question first.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from experiments.lib import artifacts as art
from experiments.lib.config import ExperimentConfig, MetricSpec
from experiments.lib.stats import (
    PairedResult,
    achieved_power,
    apply_correction,
    bootstrap_ci,
    describe,
    mcnemar_exact,
    paired_test,
    required_pairs,
)

SUBGROUP_FIELDS = ("question_type", "scope", "difficulty", "pool_chunk_length")
# metrics whose binary nature calls for McNemar even if not declared in the config
BINARY_METRICS = {"abstained", "abstention_correct", "exact_match", "has_citation"}

Key = tuple[str, int]  # (arm, budget)


@dataclass
class Table:
    """values[(arm, budget)][metric][item_id] = value (averaged over repeats)."""

    values: dict[Key, dict[str, dict[str, float]]]
    unavailable: dict[Key, dict[str, dict[str, int]]]  # reason -> count
    meta: dict[str, dict[str, Any]]  # item_id -> subgroup fields + cluster

    def metrics(self) -> list[str]:
        return sorted(
            {m for per in self.values.values() for m in per} | {m for u in self.unavailable.values() for m in u}
        )


def load_table(rows: list[dict[str, Any]]) -> Table:
    acc: dict[Key, dict[str, dict[str, list[float]]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    unavailable: dict[Key, dict[str, dict[str, int]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    meta: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = (r["arm"], int(r["budget"]))
        meta[r["item_id"]] = {f: r.get(f) for f in (*SUBGROUP_FIELDS, "cluster", "answerable")}
        for name, mv in r["metrics"].items():
            if mv["value"] is None:
                unavailable[key][name][mv.get("reason") or "unavailable"] += 1
            else:
                acc[key][name][r["item_id"]].append(float(mv["value"]))
    values = {
        k: {mn: {i: sum(v) / len(v) for i, v in items.items()} for mn, items in per.items()} for k, per in acc.items()
    }
    return Table(values, {k: {mn: dict(c) for mn, c in u.items()} for k, u in unavailable.items()}, meta)


MIN_CLUSTERS = 5  # fewer clusters make the cluster bootstrap degenerate (e.g. a single cluster has no variance)


def _clusters(t: Table, cfg: ExperimentConfig, ids: list[str]) -> list[str] | None:
    if not cfg.statistics.cluster_bootstrap:
        return None
    cl = [t.meta[i]["cluster"] for i in ids]
    return cl if len(set(cl)) >= MIN_CLUSTERS else None


def _spec(cfg: ExperimentConfig, name: str) -> MetricSpec:
    spec = cfg.metric_spec(name)
    if spec is not None:
        return spec
    lower = {
        "redundancy",
        "invalid_citation_rate",
        "context_tokens",
        "optimizer_ms",
        "generation_ms",
        "total_ms",
        "estimated_cost_usd",
        "estimated_input_tokens",
        "input_tokens",
        "output_tokens",
        "retrieval_ms",
    }
    return MetricSpec(
        name=name,
        direction="lower" if name in lower else "higher",
        kind="binary" if name in BINARY_METRICS else "continuous",
        level="context",
    )


def compare(
    t: Table,
    cfg: ExperimentConfig,
    target: Key,
    other: Key,
    spec: MetricSpec,
    items: set[str] | None = None,
) -> PairedResult:
    a = t.values.get(target, {}).get(spec.name, {})
    b = t.values.get(other, {}).get(spec.name, {})
    common = sorted(set(a) & set(b) & (items if items is not None else set(a)))
    xa, xb = [a[i] for i in common], [b[i] for i in common]
    clusters = _clusters(t, cfg, common)
    n_boot, alpha = cfg.statistics.bootstrap, cfg.statistics.alpha
    binary = spec.kind == "binary" and all(v in (0.0, 1.0) for v in xa + xb)
    if binary:
        res = mcnemar_exact(xa, xb, clusters=clusters, n_boot=n_boot, alpha=alpha, seed=cfg.seed)
        if spec.direction == "lower":  # McNemar counts "success" = 1; for lower-is-better swap wins/losses
            res = PairedResult(
                **{
                    **res.as_dict(),
                    "direction": "lower",
                    "wins": res.losses,
                    "losses": res.wins,
                    "effect_size": None if res.effect_size is None else -res.effect_size,
                }
            )
        return res
    return paired_test(xa, xb, direction=spec.direction, clusters=clusters, n_boot=n_boot, alpha=alpha, seed=cfg.seed)


def _record(family: str, metric: MetricSpec, target: Key, other: Key, res: PairedResult) -> dict[str, Any]:
    return {
        "family": family,
        "metric": metric.name,
        "metric_level": metric.level,
        "objective_aligned": metric.objective_aligned,
        "target": target[0],
        "comparator": other[0],
        "budget": target[1],
        **res.as_dict(),
    }


def _family(name: str, entries: list[tuple[MetricSpec, Key, Key, PairedResult]], cfg: ExperimentConfig) -> list[dict]:
    corrected = apply_correction([e[3] for e in entries], cfg.statistics.alpha, cfg.statistics.correction)
    return [_record(name, s, tk, ok, r) for (s, tk, ok, _), r in zip(entries, corrected, strict=True)]


def descriptives(t: Table, cfg: ExperimentConfig) -> list[dict[str, Any]]:
    out = []
    for (arm, budget), per in sorted(t.values.items()):
        for name in sorted(per):
            vals = per[name]
            ids = sorted(vals)
            xs = [vals[i] for i in ids]
            clusters = _clusters(t, cfg, ids)
            lo, hi = bootstrap_ci(
                xs, clusters=clusters, n_boot=cfg.statistics.bootstrap, alpha=cfg.statistics.alpha, seed=cfg.seed
            )
            out.append(
                {
                    "arm": arm,
                    "budget": budget,
                    "metric": name,
                    **describe(xs).as_dict(),
                    "ci_low": lo,
                    "ci_high": hi,
                    "unavailable": t.unavailable.get((arm, budget), {}).get(name, {}),
                }
            )
    for (arm, budget), unavail in sorted(t.unavailable.items()):
        for name, reasons in unavail.items():
            if name not in t.values.get((arm, budget), {}):
                out.append(
                    {
                        "arm": arm,
                        "budget": budget,
                        "metric": name,
                        **describe([]).as_dict(),
                        "ci_low": None,
                        "ci_high": None,
                        "unavailable": reasons,
                    }
                )
    return out


def decide(
    cfg: ExperimentConfig, confirmatory: list[dict[str, Any]], is_demo: bool, split: str, unreviewed: int = 0
) -> dict[str, Any]:
    """Pre-registered decision rule, applied per baseline.

    * ``supported`` - significantly better (Holm-adjusted) on >= 1 primary metric that is *not*
      objective-aligned, and not significantly worse on any primary metric;
    * ``contradicted`` - significantly worse on >= 1 primary metric and better on none;
    * ``mixed`` - significantly better on some and worse on others;
    * ``insufficient_evidence`` - nothing significant (H0 not rejected) or no data.
    Results on a demo dataset, on the dev split or with n below ``min_pairs_for_claims`` are flagged as
    not admissible for claims.
    """
    by_base: dict[str, list[dict]] = defaultdict(list)
    for r in confirmatory:
        by_base[r["comparator"]].append(r)
    verdicts = {}
    for base, rs in sorted(by_base.items()):
        tested = [r for r in rs if r["n"] > 0 and r["p_value"] is not None]
        better = [r["metric"] for r in tested if r["significant"] and r["wins"] > r["losses"]]
        worse = [r["metric"] for r in tested if r["significant"] and r["losses"] > r["wins"]]
        better_valid = [mn for mn in better if not next(r for r in rs if r["metric"] == mn)["objective_aligned"]]
        if better_valid and not worse:
            verdict = "supported"
        elif worse and not better:
            verdict = "contradicted"
        elif worse and better:
            verdict = "mixed"
        else:
            verdict = "insufficient_evidence"
        min_n = min((r["n"] for r in tested), default=0)
        reasons = []
        if is_demo:
            reasons.append("demo/synthetic dataset")
        if unreviewed:
            reasons.append(f"{unreviewed} item(s) in the split lack human-reviewed annotations")
        if split != "test":
            reasons.append(f"split is {split!r}, the confirmatory analysis uses the held-out test split")
        if min_n < cfg.statistics.min_pairs_for_claims:
            reasons.append(f"n={min_n} < min_pairs_for_claims={cfg.statistics.min_pairs_for_claims}")
        untested = [r["metric"] for r in rs if r["n"] == 0]
        if untested:
            reasons.append(f"primary metrics without data: {untested}")
        verdicts[base] = {
            "verdict": verdict,
            "better_on": better,
            "better_on_objective_aligned_only": bool(better) and not better_valid,
            "worse_on": worse,
            "min_pairs": min_n,
            "admissible_for_claims": not reasons,
            "not_admissible_because": reasons,
        }
    return verdicts


def power_analysis(cfg: ExperimentConfig, confirmatory: list[dict[str, Any]]) -> dict[str, Any]:
    a = cfg.statistics.alpha
    return {
        "method": "normal approximation for a two-sided paired test, Wilcoxon ARE 3/pi; d_z = mean diff / sd diff",
        "required_pairs_for_power_0.8": {str(d): required_pairs(d, a) for d in (0.2, 0.3, 0.5, 0.8)},
        "per_comparison": [
            {
                "metric": r["metric"],
                "comparator": r["comparator"],
                "n": r["n"],
                "observed_dz": r["cohens_dz"],
                "power_at_observed_dz": achieved_power(r["cohens_dz"], r["n"], a),
                "power_at_dz_0.3": achieved_power(0.3, r["n"], a),
                "pairs_needed_for_observed_dz": required_pairs(r["cohens_dz"], a) if r["cohens_dz"] else None,
            }
            for r in confirmatory
        ],
        "caution": "post-hoc power at the observed effect is descriptive only; plan n from a smallest effect "
        "of interest fixed in advance",
    }


def judge_stability(run_dir: Path) -> dict[str, Any] | None:
    path = run_dir / "judgments.jsonl"
    if not path.exists():
        return None
    per: dict[str, list[dict]] = defaultdict(list)
    for j in art.read_jsonl(path):
        if j.get("verdict"):
            per[j["answer_key"]].append(j["verdict"])
    multi = {k: v for k, v in per.items() if len(v) > 1}
    if not multi:
        return {"available": False, "reason": "judge.repeats = 1 (no repeated judgments to compare)"}
    out: dict[str, Any] = {"available": True, "answers_with_repeats": len(multi)}
    for f in ("correctness", "completeness", "faithfulness", "relevance"):
        spreads = [max(x[f] for x in v) - min(x[f] for x in v) for v in multi.values()]
        out[f] = {
            "exact_agreement": sum(s == 0 for s in spreads) / len(spreads),
            "within_1_point": sum(s <= 1 for s in spreads) / len(spreads),
            "mean_range": sum(spreads) / len(spreads),
        }
    return out


def analyze(run_dir: Path, alpha: float | None = None, correction: str | None = None) -> dict[str, Any]:
    cfg = ExperimentConfig.model_validate(art.read_json(run_dir / "config.json"))
    if alpha is not None or correction is not None:
        stats_cfg = cfg.statistics.model_copy(
            update={k: v for k, v in {"alpha": alpha, "correction": correction}.items() if v is not None}
        )
        cfg = cfg.model_copy(update={"statistics": stats_cfg})
    manifest = art.read_json(run_dir / "manifest.json")
    rows = list(art.read_jsonl(run_dir / "metrics.jsonl"))
    if not rows:
        raise ValueError(f"{run_dir} has no metrics - run or reevaluate first")
    t = load_table(rows)
    target = cfg.target_arm
    baselines = [a.name for a in cfg.arms_with_role("baseline")]
    variants = [a.name for a in cfg.arms if a.role in ("ablation", "sensitivity")]
    mb = cfg.main_budget

    conf = [
        (s, (target, mb), (b, mb), compare(t, cfg, (target, mb), (b, mb), s))
        for s in cfg.primary_metrics
        for b in baselines
    ]
    confirmatory = _family("confirmatory", conf, cfg)
    by_budget = [
        _family(
            f"exploratory_budget_{bud}",
            [
                (s, (target, bud), (b, bud), compare(t, cfg, (target, bud), (b, bud), s))
                for s in cfg.primary_metrics
                for b in baselines
            ],
            cfg,
        )
        for bud in cfg.budgets
        if bud != mb
    ]
    secondary = _family(
        "exploratory_secondary",
        [
            (s, (target, mb), (b, mb), compare(t, cfg, (target, mb), (b, mb), s))
            for s in cfg.secondary_metrics
            for b in baselines
        ],
        cfg,
    )
    ablations = _family(
        "ablations",
        [
            (s, (target, mb), (v, mb), compare(t, cfg, (target, mb), (v, mb), s))
            for s in cfg.primary_metrics + cfg.secondary_metrics
            for v in variants
        ],
        cfg,
    )
    subgroups = []
    for field in SUBGROUP_FIELDS:
        levels = sorted({str(m[field]) for m in t.meta.values() if m.get(field) is not None})
        for lvl in levels:
            ids = {i for i, m in t.meta.items() if str(m.get(field)) == lvl}
            for s in cfg.primary_metrics:
                for b in baselines:
                    res = compare(t, cfg, (target, mb), (b, mb), s, ids)
                    subgroups.append(
                        {
                            "subgroup": field,
                            "level": lvl,
                            **_record("subgroup", s, (target, mb), (b, mb), res),
                            "note": "exploratory, uncorrected",
                        }
                    )

    is_demo = bool(manifest.get("dataset", {}).get("is_demo"))
    split = manifest.get("split", "?")
    result = {
        "run_id": manifest.get("run_id"),
        "generated_at": art.utcnow(),
        "alpha": cfg.statistics.alpha,
        "correction": cfg.statistics.correction,
        "cluster_bootstrap": cfg.statistics.cluster_bootstrap
        and len({m["cluster"] for m in t.meta.values()}) >= MIN_CLUSTERS,
        "bootstrap_resamples": cfg.statistics.bootstrap,
        "target_arm": target,
        "baselines": baselines,
        "main_budget": mb,
        "split": split,
        "evaluation": manifest.get("evaluation"),
        "is_demo": is_demo,
        "n_items": len(t.meta),
        "n_clusters": len({m["cluster"] for m in t.meta.values()}),
        "primary_metrics": [s.model_dump() for s in cfg.primary_metrics],
        "decision": decide(
            cfg, confirmatory, is_demo, split, int(manifest.get("dataset", {}).get("unreviewed_items_in_split") or 0)
        ),
        "confirmatory": confirmatory,
        "exploratory_budgets": [r for fam in by_budget for r in fam],
        "exploratory_secondary": secondary,
        "ablations": ablations,
        "subgroups": subgroups,
        "descriptives": descriptives(t, cfg),
        "power": power_analysis(cfg, confirmatory),
        "judge_stability": judge_stability(run_dir),
        "warnings": manifest.get("warnings", [])
        + (
            [
                f"only {len({m['cluster'] for m in t.meta.values()})} document cluster(s): cluster bootstrap disabled, "
                "CIs treat questions as independent and are too narrow"
            ]
            if cfg.statistics.cluster_bootstrap and len({m["cluster"] for m in t.meta.values()}) < MIN_CLUSTERS
            else []
        ),
    }
    art.write_json(run_dir / "statistics.json", result)
    return result


def compare_runs(a: Path, b: Path, metrics: list[str] | None = None) -> dict[str, Any]:
    """Descriptive comparison of two runs (e.g. two embedding models or two code versions).

    Paired tests are computed only on (item, arm, budget) cells present in both runs, and only when the
    two runs share the same frozen pools; otherwise the comparison is reported as unpaired/descriptive.
    """
    ra, rb = list(art.read_jsonl(a / "metrics.jsonl")), list(art.read_jsonl(b / "metrics.jsonl"))
    ta, tb = load_table(ra), load_table(rb)
    pools_a = {r["item_id"]: r["pool_hash"] for r in art.read_jsonl(a / "candidates.jsonl")}
    pools_b = {r["item_id"]: r["pool_hash"] for r in art.read_jsonl(b / "candidates.jsonl")}
    same_pools = sorted(i for i in pools_a if pools_b.get(i) == pools_a[i])
    cfg = ExperimentConfig.model_validate(art.read_json(a / "config.json"))
    names = metrics or [s.name for s in cfg.primary_metrics]
    out = []
    for key in sorted(set(ta.values) & set(tb.values)):
        for name in names:
            va, vb = ta.values[key].get(name, {}), tb.values[key].get(name, {})
            common = sorted(set(va) & set(vb))
            spec = _spec(cfg, name)
            res = (
                paired_test(
                    [va[i] for i in common],
                    [vb[i] for i in common],
                    direction=spec.direction,
                    n_boot=cfg.statistics.bootstrap,
                    seed=cfg.seed,
                )
                if common
                else None
            )
            out.append(
                {
                    "arm": key[0],
                    "budget": key[1],
                    "metric": name,
                    "mean_a": describe(list(va.values())).mean,
                    "mean_b": describe(list(vb.values())).mean,
                    "paired": res.as_dict() if res else None,
                }
            )
    return {
        "run_a": str(a),
        "run_b": str(b),
        "items_with_identical_pools": len(same_pools),
        "pools_identical": len(same_pools) == len(pools_a) == len(pools_b),
        "comparisons": out,
        "note": "run A minus run B; exploratory, uncorrected",
    }
