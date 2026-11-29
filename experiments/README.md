# Experiments

Reproducible, pre-registered evaluation of context-selection strategies (Top-K, Budgeted Top-K, MMR,
SA-BCRAG). The protocol — hypotheses, metrics, statistics, decision rule, threats to validity — is in
[`../docs/experiment-protocol.md`](../docs/experiment-protocol.md); the method is described in
[`../docs/research-methodology.md`](../docs/research-methodology.md).

| Path | Purpose |
|---|---|
| `cli.py`, `__main__.py` | `python -m experiments <command>` (run from the repository root) |
| `lib/` | dataset schema, frozen pools, runner, metrics, LLM generation/judge, statistics, report, plots |
| `configs/main.json` | **pre-registered** confirmatory experiment (arms, budgets, main budget, primary metrics) |
| `configs/ablation.json`, `configs/sensitivity-dev.json` | component ablations; weight/pool/budget sensitivity (dev only) |
| `datasets/schema/` | JSON Schema of the dataset (`python -m experiments schema`) |
| `datasets/demo/` | **synthetic** demo dataset used by tests — never report its numbers |
| `datasets/rag-corpus-40/` | 172 questions over 40 arXiv RAG papers (dev 52 / test 120), AI-drafted, quotes verified by script, **awaiting human review** (`review-sheet.csv`) |
| `datasets/pilot/` | 17-question pilot over 3 RAG papers, AI-drafted and **not human-reviewed** |
| `tests/` | harness tests (no DB, no network); DB test in `backend/tests/integration/test_experiment_harness.py` |
| `results/` | run directories (git-ignored) |
| `run_experiment.py`, `analyze_results.py` | legacy API-driven grid runner (kept for the Lab UI's experiments) |

## Commands

```bash
# from the repository root; Python env = backend/.venv (uv sync --project backend --extra ml --extra research)
PY="uv run --project backend python -m experiments"

$PY validate-dataset experiments/datasets/pilot/rag-papers-pilot.json
$PY assign-splits my-dataset.json --out my-dataset.split.json --dev-ratio 0.3 --seed 42

# context-only (no LLM, no API key): freezes pools from the DB, selects, scores, analyzes, reports
$PY run --config experiments/configs/main.json --dataset <dataset.json> --split test

# full evaluation (generation + blinded judge); keys come from the environment only
ANTHROPIC_API_KEY=... $PY run --config experiments/configs/main.json --dataset <dataset.json> \
    --split test --evaluation full

$PY run ... --resume experiments/results/<run-dir>     # continue an interrupted run
$PY run ... --pools <run-dir>/candidates.jsonl         # reuse frozen pools (no DB needed)
$PY ablation    --dataset <dataset.json>               # dev split by default
$PY sensitivity --dataset <dataset.json>               # dev split only
$PY reevaluate  <run-dir>                              # recompute metrics from stored artifacts, no LLM
$PY rejudge     <run-dir> [--fresh]                    # judge stored answers again
$PY analyze     <run-dir> [--alpha 0.05 --correction holm]
$PY compare-runs <run-a> <run-b>
$PY export-manual <run-dir> --out sheet.csv --sample 50   # blinded manual evaluation
$PY import-manual <run-dir> sheet.csv --rater r1 && $PY reevaluate <run-dir>

# tests
cd experiments && ../backend/.venv/bin/python -m pytest
```

## Rules

* Never edit numbers by hand; everything in `report.md` comes from the run's artifacts.
* Tune only on `dev`; freeze weights in `configs/main.json` before running `test`.
* Report unavailable metrics as unavailable; keep `errors.jsonl` with the results.
* The demo and pilot datasets cannot support conclusions about the hypothesis (the report says so).
* Never put API keys in configs or results; the manifest stores an allow-list of settings only.
