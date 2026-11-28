"""Hermetic configuration for the experiment-harness tests (no DB, no network, no API keys)."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))

os.environ.update(
    {
        "ENVIRONMENT": "test",
        "EMBEDDING_PROVIDER": "hash",
        "LLM_PROVIDER": "none",
        "RERANKER_ENABLED": "false",
        "STORAGE_DIR": tempfile.mkdtemp(prefix="copilot-exp-test-"),
    }
)
for _var in (
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_CUSTOM_HEADERS",
    "OPENAI_BASE_URL",
    "OPENAI_API_KEY",
    "OPENAI_COMPATIBLE_API_KEY",
):
    os.environ.pop(_var, None)

import pytest  # noqa: E402

from experiments.tests.synthetic import DEMO_DATASET, build_pools  # noqa: E402


@pytest.fixture
def demo_path() -> Path:
    return DEMO_DATASET


@pytest.fixture
def demo_ds():  # type: ignore[no-untyped-def]
    from experiments.lib.dataset import load_dataset

    return load_dataset(DEMO_DATASET)


@pytest.fixture
def pools_file(tmp_path: Path, demo_ds) -> Path:  # type: ignore[no-untyped-def]
    from experiments.lib import artifacts as art

    path = tmp_path / "pools.jsonl"
    art.write_jsonl(path, (p.to_json() for p in build_pools(demo_ds)))
    return path


@pytest.fixture
def small_config(tmp_path: Path) -> Path:
    """main.json with two budgets and fast statistics (the test does not judge the numbers)."""
    import json

    raw = json.loads((REPO / "experiments" / "configs" / "main.json").read_text())
    raw["budgets"] = [256, 512]
    raw["main_budget"] = 256
    raw["statistics"]["bootstrap"] = 200
    raw["generation"]["enabled"] = False
    raw["judge"]["enabled"] = False
    path = tmp_path / "main-small.json"
    path.write_text(json.dumps(raw))
    return path
