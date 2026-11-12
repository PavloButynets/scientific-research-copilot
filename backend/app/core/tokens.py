"""Deterministic, dependency-free token counting.

The counter approximates sub-word tokenizers by counting word pieces and
punctuation. It is used consistently for chunking, budget enforcement and
metrics, so budget comparisons across strategies are internally valid even
though absolute counts differ from a specific LLM tokenizer (documented in
docs/research-methodology.md).
"""

import re

_TOKEN_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)
_LONG_WORD = 8  # words longer than this are counted as multiple sub-word pieces


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def count_tokens(text: str) -> int:
    total = 0
    for tok in _TOKEN_RE.findall(text):
        total += 1 + (len(tok) - 1) // _LONG_WORD if len(tok) > _LONG_WORD else 1
    return total
