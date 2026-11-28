"""Regression fixture: selections of every main/ablation arm on the synthetic pools.

A change here means a strategy now selects different chunks. If the change is intended, regenerate with
``UPDATE_REGRESSION=1 pytest tests/test_regression.py`` and say so in the commit message; experiment
results produced before the change are then not comparable with later ones.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np

from app.optimization.base import OptimizationRequest
from app.optimization.registry import get_strategy
from experiments.lib.config import load_config
from experiments.lib.runner import arm_pool, strategy_params
from experiments.tests.synthetic import build_pools

FIXTURE = Path(__file__).parent / "fixtures" / "regression-selections.json"
CONFIGS = Path(__file__).parents[1] / "configs"


def current(demo_ds) -> dict[str, list[str]]:
    pools = build_pools(demo_ds)
    out: dict[str, list[str]] = {}
    for cfg_name in ("main.json", "ablation.json"):
        cfg = load_config(CONFIGS / cfg_name)
        for pool in pools:
            for arm in cfg.arms:
                for budget in (256, 1024):
                    res = get_strategy(arm.strategy).run(
                        OptimizationRequest(
                            pool.query,
                            arm_pool(arm, pool.candidates),
                            budget,
                            np.asarray(pool.query_embedding, dtype=np.float32),
                            strategy_params(arm),
                        )
                    )
                    out[f"{pool.item_id}|{arm.name}|{budget}"] = res.selected_ids
    return dict(sorted(out.items()))


def test_selections_match_regression_fixture(demo_ds):
    got = current(demo_ds)
    if os.environ.get("UPDATE_REGRESSION") or not FIXTURE.exists():
        FIXTURE.write_text(json.dumps(got, indent=1) + "\n")
    expected = json.loads(FIXTURE.read_text())
    changed = [k for k in expected if expected[k] != got.get(k)]
    assert not changed, f"{len(changed)} selections changed, e.g. {changed[:5]}"
    assert set(got) == set(expected)


def test_ablation_variants_change_behaviour(demo_ds):
    got = current(demo_ds)
    full = {k.split("|")[0] + k.split("|")[2]: v for k, v in got.items() if k.split("|")[1] == "sa_bcrag"}
    for variant in ("relevance_budget_only", "no_redundancy"):
        var = {k.split("|")[0] + k.split("|")[2]: v for k, v in got.items() if k.split("|")[1] == variant}
        assert any(full[k] != var[k] for k in full), f"{variant} never differs from the full model"
