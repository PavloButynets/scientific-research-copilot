"""Reproducible evaluation harness for RAG context-selection strategies (SA-BCRAG vs baselines).

Run from the repository root with the backend environment, e.g.::

    uv run --project backend python -m experiments validate-dataset --dataset experiments/datasets/demo_dataset.json

The backend package (``app``) is made importable here so the harness reuses the production
strategies, retrieval, prompt and LLM providers instead of duplicating them.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
