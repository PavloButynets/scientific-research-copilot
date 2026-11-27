"""Run directories, JSONL checkpoints and the reproducibility manifest.

Layout of ``<output>/<run-name>/``::

    manifest.json        provenance: run id, git commit, timestamps, seed, dataset/config hashes, models, env
    config.json          the exact experiment configuration
    dataset-summary.json counts by split / type / difficulty / scope, validation warnings
    candidates.jsonl     frozen candidate pools (one line per question)
    selections.jsonl     selected context per (item, arm, budget)
    answers.jsonl        generated answers per (item, arm, budget, repeat)
    judgments.jsonl      LLM-judge prompts, raw outputs and parsed scores
    metrics.jsonl        every metric with availability and reason
    metrics.csv          wide table for analysis (empty cell = not available)
    errors.jsonl         failed or skipped examples (never hidden)
    statistics.json      paired tests, CIs, effect sizes (``analyze``)
    report.md, plots/    human-readable report (``analyze``)

No API keys are ever written: settings are copied through an allow-list.
"""

from __future__ import annotations

import json
import os
import platform
import resource
import subprocess
import sys
import uuid
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any

from experiments import REPO_ROOT

SETTINGS_ALLOWLIST = (
    "embedding_provider",
    "embedding_model",
    "embedding_dim",
    "reranker_enabled",
    "reranker_model",
    "chunk_size_tokens",
    "chunk_overlap_tokens",
    "retrieval_candidates",
    "hybrid_semantic_weight",
    "rrf_k",
    "min_evidence_similarity",
)


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def new_run_dir(output: Path, name: str) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = output / f"{stamp}_{name}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=_default) + "\n", encoding="utf-8")
    tmp.replace(path)  # atomic on POSIX


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _default(o: Any) -> Any:
    if hasattr(o, "model_dump"):
        return o.model_dump(mode="json")
    if hasattr(o, "item"):
        return o.item()
    if isinstance(o, set):
        return sorted(o)
    raise TypeError(f"not JSON serializable: {type(o).__name__}")


def _drop_partial_last_line(path: Path) -> None:
    """A crash mid-write leaves a line without a trailing newline; cut it before appending again."""
    if not path.exists() or path.stat().st_size == 0:
        return
    data = path.read_bytes()
    if data.endswith(b"\n"):
        return
    path.write_bytes(data[: data.rfind(b"\n") + 1])


class JsonlWriter:
    """Append-only JSONL with flush+fsync per record, so an interrupted run loses at most one line."""

    def __init__(self, path: Path) -> None:
        self.path = path
        _drop_partial_last_line(path)
        self._f = path.open("a", encoding="utf-8")

    def write(self, record: dict[str, Any]) -> None:
        self._f.write(json.dumps(record, ensure_ascii=False, default=_default) + "\n")
        self._f.flush()
        os.fsync(self._f.fileno())

    def close(self) -> None:
        self._f.close()

    def __enter__(self) -> JsonlWriter:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    """Yield records; a truncated last line (crash mid-write) is ignored."""
    if not path.exists():
        return
    with path.open(encoding="utf-8") as f:
        lines = f.readlines()
    for i, line in enumerate(lines):
        line = line.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            if i == len(lines) - 1:
                return
            raise


def write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, default=_default) + "\n")
    tmp.replace(path)


def git_info() -> dict[str, Any]:
    def run(*args: str) -> str | None:
        try:
            return subprocess.run(
                ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True, timeout=10
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None

    status = run("status", "--porcelain")
    return {
        "commit": run("rev-parse", "HEAD"),
        "branch": run("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": bool(status) if status is not None else None,
    }


def _version(pkg: str) -> str | None:
    try:
        return metadata.version(pkg)
    except metadata.PackageNotFoundError:
        return None


def environment() -> dict[str, Any]:
    from app.core.config import get_settings

    s = get_settings()
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "packages": {
            p: _version(p)
            for p in ("numpy", "scipy", "pydantic", "sentence-transformers", "torch", "anthropic", "matplotlib")
        },
        "settings": {k: getattr(s, k) for k in SETTINGS_ALLOWLIST},
    }


def peak_rss_mb() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / (1024 * 1024) if sys.platform == "darwin" else rss / 1024  # bytes on macOS, KiB on Linux


def new_manifest(**fields: Any) -> dict[str, Any]:
    return {
        "run_id": str(uuid.uuid4()),
        "created_at": utcnow(),
        "git": git_info(),
        "command": " ".join(sys.argv),
        "environment": environment(),
        **fields,
    }
