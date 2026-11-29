# rag-corpus-40

172 questions over 40 open-access arXiv papers on retrieval-augmented generation
(`arxiv-papers.json`: ids, titles, years, DOIs — every entry verified against the arXiv API).

* **Corpus:** PDFs downloaded from arxiv.org and ingested into the collection
  "RAG corpus (thesis evaluation)" (all-MiniLM-L6-v2, 350/60-token chunks). PDFs are not committed;
  re-download them with the ids in `arxiv-papers.json`. Documents are resolved by `sha256`, so a
  different PDF version will be reported as missing.
* **Items:** per paper 3 answerable single-document questions of different types + 1 unanswerable one,
  plus 12 two-paper comparison/synthesis questions. Drafted by an AI assistant; every quote was checked
  verbatim (and its page) against the ingested chunk text by script.
* **Splits:** by document cluster, seed 42 — dev 52 / test 120; no paper in both.
* **Status: NOT human-reviewed.** Review with `review-sheet.csv` (decision = ok / drop, optional edits),
  then `python -m experiments apply-review <dataset> review-sheet.csv --reviewer <pseudonym>`.
  Until every test item is reviewed, reports mark results as not admissible for claims.
* **Known bias:** many questions paraphrase their evidence sentence closely, which makes retrieval easier
  than for real user questions.
