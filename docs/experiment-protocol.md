# Experiment protocol: does SA-BCRAG select better context than Top-K, Budgeted Top-K and MMR?

This protocol is implemented by the `experiments` package (`python -m experiments ...`). It is
written to be **pre-registered**: the hypothesis, primary metrics, main budget, statistical tests and
decision rule are fixed in `experiments/configs/main.json` before the test split is evaluated. The
config hash is recorded in every run manifest, so later edits are detectable.

## 1. Hypotheses

* **H1.** At an equal token budget and on the *identical* candidate pool, SA-BCRAG yields better
  context (and, with generation enabled, better-grounded answers) than each baseline.
* **H0.** There is no difference between SA-BCRAG and the baseline on the primary metrics.

Wording rule: a result may say *"hypothesis supported at budget B"* or *"insufficient evidence to reject
H0"*. It never says the hypothesis is *proved*.

## 2. Design

| element | choice |
|---|---|
| unit of analysis | one question (paired across arms) |
| arms | `sa_bcrag` (target), `top_k` (k=5), `budgeted_top_k`, `mmr` (λ=0.7) |
| budgets | 512, 1024, 2048, 4096 tokens; **main budget 1024** (confirmatory) |
| candidate pool | hybrid retrieval (pgvector + full text, RRF), top 40, retrieved **once** per question over the whole resolved corpus and frozen in `candidates.jsonl` with a SHA-256 hash; every arm × budget reads the same pool and the hash is re-verified on load |
| splits | `dev` (development, tuning, ablations, sensitivity) and `test` (confirmatory only). Splits are assigned by **document cluster** (`assign-splits`), so no paper contributes to both |
| seed | 42 (call order of the LLM and judge, bootstrap, manual-evaluation sample) |
| generation | production RAG prompt (`app/rag/prompt.py`), identical for all arms, fixed model/effort/max_tokens |
| judge | separate model, blinded (never sees arm names), shuffled order, ≥ 2 repeats for stability, full prompt + raw output stored |

Weights of SA-BCRAG are the defaults in `sa_bcrag.py`. If they are changed after a sensitivity study,
this must happen **on dev only** and the new values must be frozen in `main.json` before the test run
(the CLI refuses sensitivity arms on `test` without `--exploratory`, and the report marks such runs).

## 3. Dataset

Schema: `experiments/datasets/schema/research-dataset.schema.json` (generated from
`experiments/lib/dataset.py`, validated by `python -m experiments validate-dataset`). Each item has a
stable id, question, type (definition / methodology / results / numerical / limitations / comparison /
synthesis / unanswerable), difficulty, scope (single / multi document), required documents, reference
answer, optional short answer, **gold evidence spans** (verbatim quote, document, page, section),
**claims** with the evidence that supports each, and annotation provenance (method, annotators,
reviewed flag). Validation rejects inconsistent items (unanswerable with evidence, evidence from a
document not listed, unknown claim references, duplicate or leaked questions across splits) with
messages naming the item; warnings report near-duplicates, documents shared by splits, heavy
clusters, unreviewed annotations and demo data.

Gold evidence is matched to chunks **by quote**, not by chunk id, so re-chunking does not silently
invalidate the annotation: a chunk supports a span when it belongs to the same document, its page range
contains the span page (± `page_tolerance`), and it contains at least `containment` (0.6) of the
quote's content terms.

## 4. Metrics

Context level (from the frozen pool, no LLM):

| metric | definition |
|---|---|
| `evidence_recall` ★ | gold spans covered by the selected chunks / gold spans |
| `context_precision` | selected chunks that support ≥ 1 gold span / selected chunks |
| `context_recall` | share of gold-quote content terms present in the context (soft) |
| `claim_coverage` | claims with ≥ 1 covered supporting span / claims |
| `document_recall` | required documents present in the context / required documents |
| `utility_per_token` ★ | tokens of evidence-bearing chunks / context tokens |
| `evidence_recall_per_1k_tokens` | evidence recall / (context tokens / 1000) |
| `redundancy` ★† | mean pairwise similarity of selected chunks (cosine of embeddings) |
| `pool_evidence_recall` | evidence recall of the whole pool — the ceiling for every arm |
| `unique_documents`, `unique_sections`, `mean_relevance`, `context_tokens`, `budget_utilization`, `optimizer_ms` | descriptive / efficiency |

Answer and citation level (generation required): `abstained`, `abstention_correct` (unanswerable
handling), `exact_match` (numeric-aware, on `short_answer`), `answer_token_f1`, `citation_validity`,
`invalid_citation_rate`, `citation_precision` ★ (valid cited chunks that contain gold evidence),
`citation_recall` (claims covered by cited chunks), `cited_document_correctness`, `cited_page_correctness`.

Judge level (blinded LLM judge, 1–5 rubric mapped to [0, 1], averaged over repeats):
`answer_correctness` ★, `answer_completeness`, `faithfulness`, `answer_relevance`,
`claims_supported_by_answer`, `citation_support_rate` (cited statements the judge finds supported),
`statements_with_citation`. Answerable items where the system abstained score 0 on correctness,
completeness and claims; faithfulness is undefined for them. Optional manual evaluation:
`export-manual` (blinded, seeded sample) → `import-manual` → `human_correctness`, `human_faithfulness`.

Efficiency: retrieval, selection, generation and total latency; estimated input tokens; provider
input/output tokens; cost (only if prices are configured); peak RSS in the manifest.

★ primary metric. † **objective-aligned**: SA-BCRAG optimizes this quantity directly, so a difference
is a manipulation check and cannot alone support H1.

Metrics that cannot be computed are stored as `{"value": null, "reason": ...}` and reported as
unavailable — never estimated or imputed.

## 5. Statistics

* Descriptives per arm × budget × metric: n, mean, median, std, quartiles, 95 % bootstrap CI of the mean
  (5 000 resamples). With ≥ 5 document clusters the bootstrap resamples **whole clusters** (questions
  sharing a paper are correlated); with fewer clusters it falls back to item resampling and the report
  warns that CIs are too narrow.
* Paired tests per question: Wilcoxon signed-rank (two-sided, zero differences dropped; exact for small
  n) for continuous metrics; exact McNemar for binary metrics. Effect sizes: matched-pairs
  rank-biserial correlation, Cohen's d_z, mean/median difference with bootstrap CI, wins/ties/losses.
* Families, each Holm-corrected separately: **confirmatory** (primary metrics × baselines at the main
  budget), exploratory budgets, exploratory secondary metrics, ablations. Subgroups (question type,
  scope, difficulty, short vs long chunks) are uncorrected and descriptive.
* α = 0.05. Power: pairs needed for 80 % power at d_z ∈ {0.2, 0.3, 0.5, 0.8} (normal approximation with
  the Wilcoxon ARE 3/π) — e.g. d_z = 0.3 needs ≈ 92 questions; achieved power is reported per comparison.

## 6. Decision rule (per baseline, confirmatory family only)

* **supported** — significantly better (Holm-adjusted) on ≥ 1 primary metric that is not
  objective-aligned, and significantly worse on none;
* **contradicted** — significantly worse on ≥ 1 primary metric and better on none;
* **mixed** — significantly better on some and worse on others;
* **insufficient evidence** — nothing significant.

A verdict is **admissible for claims** only if the dataset is not demo data, every item in the split is
human-reviewed, the split is `test`, every primary metric has data, and n ≥ `min_pairs_for_claims` (30).
The report prints the reasons when it is not admissible.

## 7. Ablations and sensitivity

`configs/ablation.json` (dev by default): γ=0 (no section prior), β=0 (no evidence prior), λ=0 (no
redundancy penalty), δ=0 (no coverage), `cost_exponent`=0 (no per-token normalization), relevance +
budget only, no bibliography/short-chunk pre-filter (`exclude_references=false, min_tokens=0`, i.e. the
baselines' exact pool), no best-singleton safeguard.

`configs/sensitivity-dev.json` (**dev only**): each weight ×0.5 and ×2, redundancy threshold 0.2/0.5,
pool size 10/20 (top-n of the frozen pool), MMR λ 0.5/0.9, budgets 256…8192. Subgroup tables cover
question types, single vs multi document and short vs long chunks.

## 8. Threats to validity

* **Annotation:** a small dataset annotated by the system's author can favour a strategy; independent
  annotators and inter-annotator agreement are needed for a thesis-grade claim.
* **Question wording:** AI-drafted questions often paraphrase the evidence sentence closely, which
  inflates retrieval quality relative to real user questions.
* **Gold matching:** quote containment misses paraphrased evidence and depends on PDF text extraction
  (missing spaces in some PDFs reduce term overlap).
* **Pool ceiling:** if retrieval does not put the evidence in the pool (`pool_evidence_recall`), no
  selector can recover it; selection effects are only measurable where the pool contains evidence.
* **Objective alignment:** redundancy uses SA-BCRAG's own similarity function.
* **Section classifier:** SA-BCRAG's section prior relies on heading detection; mislabelled sections
  (e.g. bibliography labelled as another section) bias it.
* **Clustering:** several questions per paper are not independent (cluster bootstrap mitigates CIs, not
  the Wilcoxon test).
* **LLM judge:** model/prompt dependence and self-preference if generator = judge (the manifest warns);
  repeats measure stability, not validity.
* **Generalization:** one embedding model (all-MiniLM-L6-v2), one chunking configuration
  (350/60 tokens), one corpus.

## 9. Reproducibility

Every run directory contains `manifest.json` (run id, git commit + dirty flag, command, timestamps, seed,
dataset path/version/SHA-256, config SHA-256, models, prompt templates, allow-listed settings — never API
keys —, package versions, corpus resolution, counts, wall time, peak memory), `config.json`,
`dataset-summary.json`, `candidates.jsonl`, `selections.jsonl`, `answers.jsonl`, `judgments.jsonl`,
`metrics.jsonl`/`metrics.csv`, `errors.jsonl`, `statistics.json`, `report.md` and `plots/` (PNG + SVG).
Runs resume after interruption (`--resume`), stored answers are re-scored without LLM calls
(`reevaluate`), and two runs can be compared (`compare-runs`).

## 10. Revision history of the target method

* **v1** (`sa_bcrag`, `configs/main.json`): first test evaluation. Dev ablations showed that per-token
  cost normalization and early stopping (non-positive gains under the redundancy penalty) cause most of
  the loss in evidence recall.
* **v2** (`sa_bcrag_v2`, `configs/main-v2.json`): adds `relevance_floor`, `fill_budget` and a tunable
  `cost_exponent`; defaults chosen on dev with a rule fixed before the grid ran
  (`configs/v2-tuning-dev.json`). The test split was evaluated a second time with v2; this repeated look
  must be reported, and v2 results are a revised-method evaluation, not an independent confirmation.
