"""Prompt construction for evidence-grounded answers with numbered citations."""

from __future__ import annotations

from app.core.tokens import count_tokens
from app.optimization.base import Candidate

INSUFFICIENT = "INSUFFICIENT_EVIDENCE"

SYSTEM_PROMPT = f"""You are a scientific research assistant. Answer the user's question using ONLY the numbered source excerpts provided. The excerpts come from scientific papers the user has imported.

Rules:
- Support every factual statement with one or more citations in square brackets that refer to the source numbers, e.g. [1] or [2, 3]. Cite only source numbers that exist.
- Do not use outside knowledge, and do not invent findings, numbers, authors or references.
- When sources disagree, describe the disagreement and cite both sides.
- If the excerpts do not contain enough evidence to answer, reply with exactly {INSUFFICIENT} on the first line, followed by one sentence describing what evidence is missing.
- Be concise and precise. Use short paragraphs or bullet points. Mention methodological limitations when they are visible in the excerpts."""


def format_source(i: int, c: Candidate) -> str:
    title = c.metadata.get("document_title") or "Untitled document"
    pages = ""
    if c.page_start:
        pages = f", p. {c.page_start}" if c.page_start == c.page_end else f", pp. {c.page_start}-{c.page_end}"
    section = f", section: {c.section}" if c.section and c.section != "other" else ""
    return f"[{i}] {title}{pages}{section}\n{c.text}"


def build_user_prompt(question: str, context: list[Candidate]) -> str:
    sources = "\n\n".join(format_source(i, c) for i, c in enumerate(context, start=1))
    return f"Sources:\n\n{sources}\n\nQuestion: {question}"


def prompt_overhead_tokens(question: str) -> int:
    """Tokens in the prompt that are not chunk text (system prompt + question + framing)."""
    return count_tokens(SYSTEM_PROMPT) + count_tokens(question) + 20
