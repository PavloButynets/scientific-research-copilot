# Research Methodology

> Topic: *Development of an Intelligent System for Scientific Publication Search and Analysis with
> Optimized Context Construction Based on Retrieval-Augmented Generation.*

This document describes the research problem, the formal model, the proposed experimental algorithm
(SA-BCRAG), the baselines, the hypotheses and the evaluation protocol. **No experimental results are
reported here yet** — results will be added only after experiments have been executed on a documented
dataset (see [Experimental methodology](#7-experimental-methodology)).

---

## 1. Research problem

A Retrieval-Augmented Generation (RAG) system answers a question *q* by retrieving passages
("chunks") from a corpus and placing a subset of them into the LLM prompt. The prompt has a finite
**context token budget** *B* — imposed by the model's context window, by latency, and by cost
(LLM pricing is linear in input tokens).

The standard approach — take the *k* most similar chunks — ignores three properties that matter for
scientific literature:

1. **Redundancy.** Overlapping chunks (e.g. the abstract and the conclusion restating the same
   finding, or overlapping sliding-window chunks) consume budget without adding information.
2. **Document structure.** Scientific papers have a conventional structure (IMRaD). The section a
   passage comes from carries information about its role: a question about *limitations* is best
   answered by Limitations/Discussion sections, a question about *how* a method works by Methods.
   Bibliography fragments are almost never useful evidence.
3. **Cost asymmetry.** Chunks have different lengths. A long, moderately relevant chunk can crowd out
   two short, highly relevant ones; relevance should be traded off against token cost.

The research question is therefore:

> **RQ.** Under a fixed token budget, can a context-selection procedure that jointly accounts for
> relevance, evidence quality, scientific section structure, coverage and redundancy select contexts
> that are more informative per token than relevance-only (Top-K, Budgeted Top-K) and
> diversity-aware (MMR) baselines — and does that translate into better RAG answers?

## 2. Formal model

Let *V* = {1, …, n} be the candidate pool returned by the retriever for query *q*. Every candidate *i* has

| Symbol | Meaning | Source in code |
|---|---|---|
| *t_i* ∈ ℕ | token cost | `DocumentChunk.token_count` (`app/core/tokens.py`) |
| *r_i* ∈ [0,1] | normalized relevance | min–max normalized hybrid RRF score (or reranker score) — `app/retrieval/hybrid.py` |
| *q_i* ∈ [0,1] | evidence-quality prior | `app/optimization/evidence.py` |
| *sec_i* | section label (abstract, introduction, related_work, methods, results, discussion, limitations, conclusion, references, other) | `app/documents/extraction.py`, `app/optimization/sections.py` |
| *s_ij* ∈ [0,1] | pairwise similarity — cosine of embeddings clipped at 0 (Jaccard fallback when embeddings are absent) | `app/optimization/similarity.py` |

**Context selection** is the problem

    maximize  F(S)   subject to   S ⊆ V,   Σ_{i∈S} t_i ≤ B.

It is a budgeted (knapsack-constrained) set-function maximization problem and is NP-hard in general
(it contains 0/1 knapsack as the special case of a modular *F*).

## 3. Proposed approach: SA-BCRAG

**SA-BCRAG — Scientific-Aware Budget-Constrained RAG** is an *experimental* context-selection
algorithm implemented in `backend/app/optimization/sa_bcrag.py`. It is a proposal to be evaluated, not
a claimed contribution; the literature on submodular summarization (Lin & Bilmes, 2010/2011) and
MMR (Carbonell & Goldstein, 1998) already covers the general idea of diversity-aware budgeted
selection. The specific contribution under study is the combination with scientific document
structure and query intent.

### 3.1 Objective

    F(S) = α·R(S) + β·Q(S) + γ·A(S) + δ·C(S) − λ·D(S)

| Term | Definition | Property |
|---|---|---|
| Relevance | R(S) = Σ_{i∈S} r_i | modular |
| Evidence quality | Q(S) = Σ_{i∈S} q_i | modular |
| Section awareness | A(S) = Σ_{i∈S} w(sec_i \| q) | modular |
| Information coverage | C(S) = Σ_{j∈V} r_j · max_{i∈S} s_ij  /  Σ_{j∈V} r_j | monotone submodular (relevance-weighted facility location) |
| Redundancy | D(S) = Σ_{i<j∈S} max(0, s_ij − τ) / (1 − τ) | supermodular |

Coefficients α, β, γ, δ, λ, the redundancy threshold τ, the cost exponent ρ (below) and a minimum
chunk size are configurable per request (`params`) and exposed in the Optimization Lab UI.
Defaults: α=1.0, β=0.3, γ=0.4, δ=1.0, λ=0.8, τ=0.35, ρ=1.0, min_tokens=15.

Since R, Q, A are modular, C is submodular and −D is submodular, *F* is **submodular but not
monotone** (adding a highly redundant chunk can decrease *F*).

### 3.2 Query-aware section weights

The query is mapped to a soft intent distribution *p(intent | q)* over
{methodology, results, limitations, comparison, background, general} by keyword matching
(`detect_intents`). Each intent has a prior table *W[intent][section]* ∈ [0,1]
(`SECTION_WEIGHTS`). The section weight is the mixture

    w(sec | q) = Σ_intent p(intent | q) · W[intent][sec].

References always have weight 0 and are additionally excluded from the candidate pool, together with
fragments shorter than `min_tokens`.

### 3.3 Evidence-quality prior

*q_i* is a transparent heuristic in [0,1] combining: density of quantitative statements (numbers,
percentages), statistical/evaluation vocabulary (p-values, accuracy, F1, baseline, ablation …),
explicit methodological claims ("we propose/evaluate …", "dataset", "participants"), in-text citation
markers, and length adequacy; bibliography-like fragments are penalized. It is a prior whose value is
an empirical question (ablation β = 0).

### 3.4 Optimizer

Greedy marginal utility per token (cost-benefit greedy):

    i* = argmax_{i ∉ S, t_i ≤ B − t(S)}  Δ(i | S) / t_i^ρ,      Δ(i | S) = F(S ∪ {i}) − F(S)

with the marginal gain computed incrementally in O(n) per candidate:

    Δ(i | S) = α r_i + β q_i + γ w_i + δ ΔC(i | S) − λ Σ_{j∈S} max(0, s_ij − τ)/(1 − τ)

The loop stops when no feasible candidate has a positive marginal gain or no candidate fits the
remaining budget. Finally, the greedy set is compared with the best feasible singleton and the
better one is returned ("modified greedy", Khuller, Moss & Naor 1999; Lin & Bilmes 2010). For
**monotone** submodular objectives this procedure has a constant-factor approximation guarantee;
because of the redundancy penalty our *F* is non-monotone and **no formal guarantee is claimed** —
the method is a heuristic.

Complexity: O(k · n²) for k selected chunks and n candidates (n ≤ 200 in the API), measured at
single-digit milliseconds for n = 40.

### 3.5 Guarantees enforced in code

* **Hard budget constraint** — `validate_result` raises `BudgetViolationError` if any strategy returns
  more than *B* tokens; tested for every strategy on randomized pools and budgets {0, 1, 50, … 100 000}.
* **Determinism** — no randomness; ties are broken by (relevance desc, chunk id asc), so the result
  is independent of input order (tested by shuffling).
* **Diagnostics** — every selection step records the marginal gain, gain per token and per-component
  contributions; every rejected candidate records a reason (`over_budget`, `non_positive_gain`,
  `below_min_tokens`, `excluded_section`, `not_in_top_k`, `below_min_relevance`). For SA-BCRAG the
  sum of recorded marginal gains equals the final objective value (tested).

## 4. Baselines

All strategies implement the same interface (`ContextStrategy.run(OptimizationRequest) →
OptimizationResult`) and receive the *same* candidate pool, so differences are attributable to the
selection step alone.

| Strategy | Module | Behaviour |
|---|---|---|
| **Top-K** | `top_k.py` | the *k* most relevant chunks, truncated to the longest relevance-ordered prefix that fits *B* (typical naïve RAG) |
| **Budgeted Top-K** | `budgeted_top_k.py` | relevance order, skip chunks that don't fit, continue filling (greedy knapsack by relevance) |
| **MMR** | `mmr.py` | λ·rel − (1−λ)·max-sim-to-selected, budget-feasible items only |
| **SA-BCRAG** | `sa_bcrag.py` | Section 3 |

## 5. Hypotheses

* **H1 (efficiency).** At equal budgets, SA-BCRAG yields lower context redundancy than Top-K and
  Budgeted Top-K, with evidence recall not lower than Budgeted Top-K.
* **H2 (structure).** For intent-specific questions (methodology / results / limitations), the share
  of selected chunks from the matching sections is higher for SA-BCRAG than for the baselines, and
  this improves evidence recall on such questions.
* **H3 (answer quality).** With a fixed LLM, answers produced from SA-BCRAG contexts have higher
  faithfulness and answer correctness than baseline contexts at small budgets (≤ 1 000 tokens), with
  the gap shrinking as *B* grows.
* **H0** for each of the above: no difference. Hypotheses are tested, not assumed.

## 6. Evaluation metrics

Implemented in `backend/app/evaluation/metrics.py`. Every metric is stored as
`{value, available, reason, kind}`; metrics that need ground truth or an external evaluator are
stored as **unavailable** with a reason rather than estimated.

| Metric | Kind | Definition | Status |
|---|---|---|---|
| Context tokens / budget utilization | measured | Σ t_i, Σ t_i / B | implemented |
| Redundancy | measured | mean pairwise similarity of selected chunks | implemented |
| Pool coverage | proxy (unsupervised) | relevance-weighted facility-location coverage of the candidate pool | implemented |
| Evidence recall | ground truth | \|selected ∩ relevant\| / \|relevant\| | needs `relevant_chunk_ids` in the dataset |
| Latency | measured | wall-clock selection (+ generation) time | implemented |
| Citation validity | measured | share of `[n]` markers that point to provided sources | needs generated answers (LLM configured) |
| Answer token-F1 | ground truth | lexical F1 between answer and reference answer | needs reference answers + LLM |
| Faithfulness, answer correctness | LLM judge | Ragas metrics | **unavailable** until a judge LLM is configured (planned) |
| Estimated cost | estimate | tokens × configured price per Mtok | implemented (labelled "estimate") |

## 7. Experimental methodology

> The confirmatory protocol (pre-registered primary metrics, dev/test split, frozen pools, statistics,
> decision rule, threats to validity) is specified in [`experiment-protocol.md`](experiment-protocol.md)
> and implemented by `python -m experiments`. The items below describe the general approach.

1. **Corpus.** A fixed research collection of open-access papers ingested through the application
   (PDF → section-aware chunks → embeddings). The collection id, embedding model, chunk size and
   overlap are recorded with every run (`ExperimentRun.config_snapshot`, `Document.processing_config`).
2. **Dataset.** A JSON list of questions, each optionally annotated with `reference_answer` and
   `relevant_chunk_ids` (manual annotation via the chunk viewer). Questions are stratified by intent
   (methodology / results / limitations / comparison / background). Template:
   `experiments/datasets/example_dataset.json`.
3. **Protocol.** For each question, retrieval is executed **once** and the same candidate pool is
   given to every strategy × budget cell (budgets e.g. {250, 500, 1 000, 2 000}). This isolates the
   selection step.
4. **Ablations.** SA-BCRAG with β=0 (no evidence prior), γ=0 (no section awareness), δ=0 (no coverage),
   λ=0 (no redundancy penalty), ρ=0 (cost-agnostic) — run as separate experiments using
   `strategy_params`.
5. **Statistics.** Per-question paired comparisons (Wilcoxon signed-rank test, `scipy.stats.wilcoxon`)
   between SA-BCRAG and each baseline per budget; report mean ± std, effect sizes, and the number of
   questions. Multiple comparisons are corrected (Holm–Bonferroni).
6. **Reproducibility.** Strategies are deterministic; experiment configuration, dataset and seed are
   persisted; embedding model and LLM model/effort are logged. Results exported to
   `experiments/results/` are produced only by `experiments/run_experiment.py` against a live system.

## 8. Limitations

* **Token counter.** A deterministic regex-based approximation is used for chunking, budgets and
  metrics. It is internally consistent across strategies, but absolute counts differ from any specific
  LLM tokenizer (budgets should be read as "approximate tokens").
* **Section detection** is heuristic (heading keywords + typographic emphasis). Unusual layouts,
  two-column PDFs with interleaved headings and scanned PDFs (no OCR) degrade it; unmatched text is
  labelled `other`.
* **Evidence quality** and **intent detection** are hand-crafted heuristics in English; they may encode
  biases toward quantitative papers.
* **Non-monotone objective** — the approximation guarantee of the modified greedy algorithm does not
  formally apply.
* **Evaluation** — faithfulness/correctness require an LLM judge, which itself has known biases;
  lexical F1 under-rewards paraphrases. Small, manually annotated datasets limit statistical power.
* **Embedding model** — the default (all-MiniLM-L6-v2, 384-d) is a general-purpose model, not a
  scientific one; changing the dimensionality requires a migration.

## References

* Carbonell, J., & Goldstein, J. (1998). The use of MMR, diversity-based reranking for reordering
  documents and producing summaries. *SIGIR*.
* Khuller, S., Moss, A., & Naor, J. (1999). The budgeted maximum coverage problem. *Information
  Processing Letters*, 70(1).
* Lin, H., & Bilmes, J. (2010). Multi-document summarization via budgeted maximization of submodular
  functions. *NAACL-HLT*.
* Lin, H., & Bilmes, J. (2011). A class of submodular functions for document summarization. *ACL*.
* Lewis, P., et al. (2020). Retrieval-augmented generation for knowledge-intensive NLP tasks. *NeurIPS*.
* Cormack, G., Clarke, C., & Büttcher, S. (2009). Reciprocal rank fusion outperforms Condorcet and
  individual rank learning methods. *SIGIR*.
* Es, S., et al. (2024). RAGAS: Automated evaluation of retrieval augmented generation. *EACL (demos)*.
