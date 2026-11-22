# Experiments

Reproducible evaluation of context-selection strategies (Top-K, Budgeted Top-K, MMR, SA-BCRAG).
See [`../docs/research-methodology.md`](../docs/research-methodology.md) for the protocol.

| Path | Purpose |
|---|---|
| `datasets/` | question sets (`example_dataset.json` is a **template**; annotate `relevant_chunk_ids` / `reference_answer` for ground-truth metrics) |
| `run_experiment.py` | creates an experiment via the API, runs it in the worker, exports `run.json` + `results.csv` |
| `analyze_results.py` | paired Wilcoxon tests with Holm–Bonferroni correction on an exported run |
| `notebooks/` | exploratory analysis notebooks (read exported results only) |
| `results/` | exported runs (git-ignored except reviewed exports) |

```bash
# 1. ingest papers into a collection through the UI or API, note the collection id
# 2. run the grid
python experiments/run_experiment.py --collection <COLLECTION_ID> \
    --dataset experiments/datasets/example_dataset.json --budgets 250 500 1000 2000
# 3. ablation example: SA-BCRAG without section awareness
python experiments/run_experiment.py --collection <COLLECTION_ID> --name ablation-gamma0 \
    --dataset experiments/datasets/example_dataset.json --strategies sa_bcrag \
    --params '{"sa_bcrag": {"gamma": 0}}'
# 4. statistics
cd backend && uv run python ../experiments/analyze_results.py ../experiments/results/<RUN_DIR>
```

**Rules:** never edit exported numbers by hand; record the collection, embedding model, chunking
parameters and LLM (if any) with each reported result; metrics marked unavailable must be reported as
unavailable.
