"""Paired statistics for comparing strategies evaluated on the same questions.

* descriptive statistics (mean, median, sample std, quartiles)
* percentile bootstrap CIs, optionally *cluster* bootstrap (resampling whole documents/clusters, so
  several questions about one paper are not treated as independent)
* Wilcoxon signed-rank test (two-sided, zero differences dropped - "wilcox" method) with the
  matched-pairs rank-biserial correlation as effect size, plus Cohen's d_z and the paired mean
  difference with a bootstrap CI
* exact McNemar test for paired binary outcomes
* Holm-Bonferroni step-down correction
* sample size needed to detect a given standardized paired effect (normal approximation, adjusted by
  the Wilcoxon asymptotic relative efficiency 3/pi)
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Literal

import numpy as np
from scipy import stats as sps

Direction = Literal["higher", "lower"]
EPS = 1e-12


@dataclass(frozen=True)
class Describe:
    n: int
    mean: float | None
    median: float | None
    std: float | None
    q1: float | None
    q3: float | None
    min: float | None
    max: float | None

    def as_dict(self) -> dict:
        return asdict(self)


def describe(values: Sequence[float]) -> Describe:
    x = np.asarray(values, dtype=float)
    if x.size == 0:
        return Describe(0, None, None, None, None, None, None, None)
    q1, med, q3 = np.percentile(x, [25, 50, 75])
    return Describe(
        n=int(x.size),
        mean=float(x.mean()),
        median=float(med),
        std=float(x.std(ddof=1)) if x.size > 1 else 0.0,
        q1=float(q1),
        q3=float(q3),
        min=float(x.min()),
        max=float(x.max()),
    )


def bootstrap_ci(
    values: Sequence[float],
    *,
    clusters: Sequence[str] | None = None,
    n_boot: int = 5000,
    alpha: float = 0.05,
    seed: int = 0,
) -> tuple[float | None, float | None]:
    """Percentile CI of the mean. With ``clusters``, whole clusters are resampled with replacement."""
    x = np.asarray(values, dtype=float)
    if x.size == 0:
        return None, None
    if x.size == 1:
        return float(x[0]), float(x[0])
    rng = np.random.default_rng(seed)
    if clusters is None:
        idx = rng.integers(0, x.size, size=(n_boot, x.size))
        means = x[idx].mean(axis=1)
    else:
        if len(clusters) != x.size:
            raise ValueError("clusters must align with values")
        keys = sorted(set(clusters))
        groups = [x[[i for i, c in enumerate(clusters) if c == k]] for k in keys]
        sums = np.array([g.sum() for g in groups])
        counts = np.array([g.size for g in groups])
        pick = rng.integers(0, len(groups), size=(n_boot, len(groups)))
        means = sums[pick].sum(axis=1) / counts[pick].sum(axis=1)
    lo, hi = np.percentile(means, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return float(lo), float(hi)


def rank_biserial(diffs: Sequence[float]) -> float | None:
    """Matched-pairs rank-biserial correlation: (W+ - W-) / (W+ + W-) over non-zero differences."""
    d = np.asarray([v for v in diffs if abs(v) > EPS], dtype=float)
    if d.size == 0:
        return None
    ranks = sps.rankdata(np.abs(d))
    w_pos, w_neg = ranks[d > 0].sum(), ranks[d < 0].sum()
    return float((w_pos - w_neg) / (w_pos + w_neg))


@dataclass(frozen=True)
class PairedResult:
    test: str
    n: int
    direction: Direction
    mean_target: float | None
    mean_baseline: float | None
    mean_diff: float | None  # target - baseline (raw, not oriented)
    median_diff: float | None
    diff_ci_low: float | None
    diff_ci_high: float | None
    wins: int  # target better, according to ``direction``
    ties: int
    losses: int
    statistic: float | None
    p_value: float | None
    effect_size: float | None  # oriented: > 0 means target better
    effect_size_name: str
    cohens_dz: float | None
    note: str | None = None
    p_adjusted: float | None = None
    significant: bool | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def paired_test(
    target: Sequence[float],
    baseline: Sequence[float],
    *,
    direction: Direction = "higher",
    clusters: Sequence[str] | None = None,
    n_boot: int = 5000,
    alpha: float = 0.05,
    seed: int = 0,
) -> PairedResult:
    a, b = np.asarray(target, dtype=float), np.asarray(baseline, dtype=float)
    if a.shape != b.shape:
        raise ValueError("paired samples must have the same length")
    n = int(a.size)
    sign = 1.0 if direction == "higher" else -1.0
    d = a - b
    o = sign * d
    wins, losses = int((o > EPS).sum()), int((o < -EPS).sum())
    ties = n - wins - losses
    if n == 0:
        return PairedResult(
            "wilcoxon",
            0,
            direction,
            None,
            None,
            None,
            None,
            None,
            None,
            0,
            0,
            0,
            None,
            None,
            None,
            "rank_biserial",
            None,
            "no paired observations",
        )
    lo, hi = bootstrap_ci(d, clusters=clusters, n_boot=n_boot, alpha=alpha, seed=seed)
    sd = float(d.std(ddof=1)) if n > 1 else 0.0
    dz = float(sign * d.mean() / sd) if sd > EPS else None
    rb = rank_biserial(o)
    stat: float | None
    p: float | None
    note = None
    if wins + losses == 0:
        stat, p, note = None, 1.0, "all paired differences are zero"
    elif wins + losses < 6:
        res = sps.wilcoxon(d, zero_method="wilcox", alternative="two-sided", method="exact")
        stat, p = float(res.statistic), float(res.pvalue)
        note = f"only {wins + losses} non-zero differences: the test has almost no power"
    else:
        res = sps.wilcoxon(d, zero_method="wilcox", alternative="two-sided")
        stat, p = float(res.statistic), float(res.pvalue)
    return PairedResult(
        test="wilcoxon",
        n=n,
        direction=direction,
        mean_target=float(a.mean()),
        mean_baseline=float(b.mean()),
        mean_diff=float(d.mean()),
        median_diff=float(np.median(d)),
        diff_ci_low=lo,
        diff_ci_high=hi,
        wins=wins,
        ties=ties,
        losses=losses,
        statistic=stat,
        p_value=p,
        effect_size=rb,
        effect_size_name="rank_biserial",
        cohens_dz=dz,
        note=note,
    )


def mcnemar_exact(
    target: Sequence[bool | float],
    baseline: Sequence[bool | float],
    *,
    clusters: Sequence[str] | None = None,
    n_boot: int = 5000,
    alpha: float = 0.05,
    seed: int = 0,
) -> PairedResult:
    """Exact McNemar test (binomial on discordant pairs) for paired binary outcomes (1 = success)."""
    a = np.asarray(target, dtype=float) > 0.5
    b = np.asarray(baseline, dtype=float) > 0.5
    n = int(a.size)
    wins, losses = int((a & ~b).sum()), int((~a & b).sum())
    ties = n - wins - losses
    if n == 0:
        return PairedResult(
            "mcnemar_exact",
            0,
            "higher",
            None,
            None,
            None,
            None,
            None,
            None,
            0,
            0,
            0,
            None,
            None,
            None,
            "odds_ratio_log",
            None,
            "no paired observations",
        )
    d = a.astype(float) - b.astype(float)
    lo, hi = bootstrap_ci(d, clusters=clusters, n_boot=n_boot, alpha=alpha, seed=seed)
    disc = wins + losses
    p = 1.0 if disc == 0 else float(sps.binomtest(min(wins, losses), disc, 0.5).pvalue)
    log_or = math.log((wins + 0.5) / (losses + 0.5))  # Haldane-corrected discordant odds ratio
    return PairedResult(
        test="mcnemar_exact",
        n=n,
        direction="higher",
        mean_target=float(a.mean()),
        mean_baseline=float(b.mean()),
        mean_diff=float(d.mean()),
        median_diff=float(np.median(d)),
        diff_ci_low=lo,
        diff_ci_high=hi,
        wins=wins,
        ties=ties,
        losses=losses,
        statistic=float(disc),
        p_value=p,
        effect_size=log_or,
        effect_size_name="log_odds_ratio_discordant",
        cohens_dz=None,
        note=None if disc else "no discordant pairs",
    )


def holm(p_values: Sequence[float | None]) -> list[float | None]:
    """Holm-Bonferroni adjusted p-values (monotone); ``None`` entries are passed through."""
    idx = [i for i, p in enumerate(p_values) if p is not None]
    m_tests = len(idx)
    out: list[float | None] = [None] * len(p_values)
    running = 0.0
    for rank, i in enumerate(sorted(idx, key=lambda j: p_values[j])):  # type: ignore[arg-type,return-value]
        p = p_values[i]
        assert p is not None
        running = max(running, min(1.0, (m_tests - rank) * p))
        out[i] = running
    return out


def apply_correction(results: list[PairedResult], alpha: float, method: str = "holm") -> list[PairedResult]:
    if method == "none":
        adj = [r.p_value for r in results]
    elif method == "holm":
        adj = holm([r.p_value for r in results])
    else:
        raise ValueError(f"unknown correction {method!r}")
    return [
        PairedResult(**{**r.as_dict(), "p_adjusted": a, "significant": None if a is None else a < alpha})
        for r, a in zip(results, adj, strict=True)
    ]


WILCOXON_ARE = 3 / math.pi  # asymptotic relative efficiency vs the paired t-test under normality


def required_pairs(effect_dz: float, alpha: float = 0.05, power: float = 0.8, wilcoxon: bool = True) -> int | None:
    """Pairs needed to detect a standardized paired effect d_z (two-sided), normal approximation."""
    if not effect_dz or not math.isfinite(effect_dz):
        return None
    z_a = sps.norm.ppf(1 - alpha / 2)
    z_b = sps.norm.ppf(power)
    n = ((z_a + z_b) / abs(effect_dz)) ** 2
    if wilcoxon:
        n /= WILCOXON_ARE
    return math.ceil(n)


def achieved_power(effect_dz: float | None, n: int, alpha: float = 0.05, wilcoxon: bool = True) -> float | None:
    """Approximate power of the two-sided test for an assumed true effect d_z with n pairs."""
    if effect_dz is None or n < 2 or not math.isfinite(effect_dz):
        return None
    n_eff = n * (WILCOXON_ARE if wilcoxon else 1.0)
    z_a = sps.norm.ppf(1 - alpha / 2)
    shift = abs(effect_dz) * math.sqrt(n_eff)
    return float(sps.norm.cdf(shift - z_a) + sps.norm.cdf(-shift - z_a))
