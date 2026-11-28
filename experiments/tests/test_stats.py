import math

import numpy as np
import pytest

from experiments.lib.stats import (
    achieved_power,
    apply_correction,
    bootstrap_ci,
    describe,
    holm,
    mcnemar_exact,
    paired_test,
    required_pairs,
)


def test_describe():
    d = describe([1, 2, 3, 4])
    assert (d.n, d.mean, d.median, d.min, d.max) == (4, 2.5, 2.5, 1, 4)
    assert d.std == pytest.approx(np.std([1, 2, 3, 4], ddof=1))
    assert describe([]).mean is None


def test_bootstrap_is_seeded_and_brackets_the_mean():
    x = np.random.default_rng(0).normal(1, 1, 50)
    a = bootstrap_ci(x, seed=3)
    assert a == bootstrap_ci(x, seed=3)
    assert a[0] < x.mean() < a[1]
    clusters = [str(i // 10) for i in range(50)]
    lo, hi = bootstrap_ci(x, clusters=clusters, seed=3)
    assert lo < x.mean() < hi


def test_cluster_bootstrap_is_wider_for_clustered_data():
    x = np.repeat([0.0, 1.0, 0.2, 0.9, 0.5], 10)  # 5 clusters of identical values
    clusters = [str(i // 10) for i in range(50)]
    plain = bootstrap_ci(x, seed=1)
    clust = bootstrap_ci(x, clusters=clusters, seed=1)
    assert clust[1] - clust[0] > plain[1] - plain[0]


def test_paired_test_all_ties():
    r = paired_test([0.5] * 10, [0.5] * 10)
    assert r.p_value == 1.0 and r.ties == 10 and r.note


def test_paired_test_detects_clear_difference_and_direction():
    rng = np.random.default_rng(1)
    b = rng.uniform(0, 1, 40)
    a = b + 0.2 + rng.normal(0, 0.05, 40)
    r = paired_test(a, b, direction="higher")
    assert r.p_value < 1e-6 and r.wins == 40 and r.effect_size == pytest.approx(1.0)
    r_low = paired_test(a, b, direction="lower")  # for a lower-is-better metric the target is worse
    assert r_low.losses == 40 and r_low.effect_size == pytest.approx(-1.0)


def test_paired_test_small_sample_note():
    r = paired_test([1, 2, 3], [0, 1, 2])
    assert "power" in (r.note or "")


def test_mcnemar():
    a = [1] * 12 + [0] * 3 + [1] * 5
    b = [0] * 12 + [1] * 3 + [1] * 5
    r = mcnemar_exact(a, b)
    assert (r.wins, r.losses, r.ties) == (12, 3, 5)
    assert r.p_value == pytest.approx(0.03515625)
    assert mcnemar_exact([1, 0], [1, 0]).p_value == 1.0


def test_holm_matches_reference():
    assert holm([0.01, 0.04, 0.03, None]) == pytest.approx([0.03, 0.06, 0.06, None], nan_ok=True)
    rs = apply_correction([paired_test([1, 2, 3, 4, 5, 6, 7], [0] * 7), paired_test([0] * 7, [0] * 7)], 0.05)
    assert rs[0].p_adjusted == pytest.approx(min(1, 2 * rs[0].p_value))
    assert rs[1].significant is False


def test_power():
    assert required_pairs(0.5) == math.ceil(((1.959964 + 0.841621) / 0.5) ** 2 / (3 / math.pi))
    assert required_pairs(0.3) > required_pairs(0.5)
    assert achieved_power(0.5, 100) > achieved_power(0.5, 20)
    assert achieved_power(None, 10) is None
