"""Answer generation and LLM-as-a-judge, built on the production LLM providers.

Generation uses exactly the production prompt (``app.rag.prompt``) for every arm. The judge scores
one answer at a time with a structured rubric; it never sees the arm/strategy name (blinding), the
evaluation order is shuffled with the run seed, and the full prompt plus the raw output are stored.
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.llm.base import LLMProvider
from app.optimization.base import Candidate
from app.rag.prompt import SYSTEM_PROMPT, build_user_prompt
from experiments.lib.config import LLMConfig
from experiments.lib.dataset import DatasetItem
from experiments.lib.metrics import Metric, m


class MissingCredentialsError(RuntimeError):
    pass


def make_provider(cfg: LLMConfig, role: str) -> LLMProvider:
    """Build a provider from the experiment config; credentials come from the environment only."""
    from app.core.config import Settings

    base = Settings()
    s = Settings(
        llm_provider=cfg.provider,
        llm_model=cfg.model,
        llm_effort=cfg.effort,
        llm_max_tokens=cfg.max_tokens,
        llm_timeout_s=cfg.timeout_s,
        openai_compatible_base_url=cfg.base_url or base.openai_compatible_base_url,
    )
    if not s.llm_configured:
        need = "ANTHROPIC_API_KEY" if cfg.provider == "anthropic" else "OPENAI_COMPATIBLE_BASE_URL (and API key)"
        raise MissingCredentialsError(
            f"{role} is enabled ({cfg.provider}/{cfg.model}) but {need} is not set. "
            "Export it in the environment (never in the config file), or run with --evaluation context."
        )
    if cfg.provider == "anthropic":
        from app.llm.anthropic_provider import AnthropicProvider

        return AnthropicProvider(s)
    from app.llm.openai_compatible import OpenAICompatibleProvider

    return OpenAICompatibleProvider(s)


def generation_prompt(question: str, context: list[Candidate]) -> tuple[str, str]:
    return SYSTEM_PROMPT, build_user_prompt(question, context)


# ----------------------------------------------------------------------------- judge
JUDGE_SYSTEM = """You are a strict evaluator of answers produced by a scientific question-answering system.
You receive: a question, a reference answer and a list of reference claims written by a human annotator,
the numbered source excerpts the system was given, and the system's answer (citations look like [n]).

Score using ONLY these materials. Do not reward style or length. Respond with a single JSON object and nothing else:
{
  "correctness":  1-5,  // 5 = every statement agrees with the reference answer; 1 = mostly wrong or contradicts it
  "completeness": 1-5,  // 5 = covers all reference claims; 1 = covers none
  "faithfulness": 1-5,  // 5 = every statement is supported by the provided excerpts; 1 = mostly unsupported
  "relevance":    1-5,  // 5 = directly answers the question; 1 = off-topic
  "claims": [{"id": "<claim id>", "stated": "yes" | "partial" | "no"}],          // one entry per reference claim
  "statements": [{"text": "<short paraphrase>", "citations": [<n>, ...], "supported": "yes" | "partial" | "no"}],
                  // split the answer into factual statements; "supported" = the CITED excerpts support it
                  // (use "no" when a statement has no citation)
  "rationale": "<at most two sentences>"
}"""


def judge_prompt(item: DatasetItem, context: list[Candidate], answer: str) -> str:
    claims = "\n".join(f"- {c.id}: {c.text}" for c in item.claims)
    sources = build_user_prompt(item.question, context).split("\n\nQuestion:")[0]
    return (
        f"Question: {item.question}\n\n"
        f"Reference answer: {item.reference_answer}\n\n"
        f"Reference claims:\n{claims}\n\n"
        f"{sources}\n\n"
        f"System answer:\n{answer}"
    )


class _ClaimVerdict(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    stated: Literal["yes", "partial", "no"]


class _Statement(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = ""
    citations: list[int] = Field(default_factory=list)
    supported: Literal["yes", "partial", "no"]


class JudgeVerdict(BaseModel):
    model_config = ConfigDict(extra="ignore")
    correctness: int = Field(ge=1, le=5)
    completeness: int = Field(ge=1, le=5)
    faithfulness: int = Field(ge=1, le=5)
    relevance: int = Field(ge=1, le=5)
    claims: list[_ClaimVerdict] = Field(default_factory=list)
    statements: list[_Statement] = Field(default_factory=list)
    rationale: str = ""


class JudgeParseError(ValueError):
    pass


_OBJ = re.compile(r"\{.*\}", re.DOTALL)
_PARTIAL = {"yes": 1.0, "partial": 0.5, "no": 0.0}


def parse_verdict(raw: str) -> JudgeVerdict:
    match = _OBJ.search(raw)
    if not match:
        raise JudgeParseError("judge output contains no JSON object")
    try:
        return JudgeVerdict.model_validate(json.loads(match.group(0)))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise JudgeParseError(f"invalid judge JSON: {exc}") from exc


JUDGE_METRICS = (
    "answer_correctness",
    "answer_completeness",
    "faithfulness",
    "answer_relevance",
    "claims_supported_by_answer",
    "citation_support_rate",
    "statements_with_citation",
)


def judge_metrics(item: DatasetItem, verdicts: list[JudgeVerdict]) -> dict[str, Metric]:
    """Average over judge repeats. 1-5 scales are mapped linearly to [0, 1]."""
    if not verdicts:
        return {k: m(None, "judge not run") for k in JUDGE_METRICS}

    def mean(xs: list[float]) -> float | None:
        return sum(xs) / len(xs) if xs else None

    def scale(v: int) -> float:
        return (v - 1) / 4

    claim_ids = {c.id for c in item.claims}
    claim_scores, support, cited_share = [], [], []
    for v in verdicts:
        per = {c.id: _PARTIAL[c.stated] for c in v.claims if c.id in claim_ids}
        claim_scores.append(sum(per.get(cid, 0.0) for cid in claim_ids) / len(claim_ids) if claim_ids else 0.0)
        cited = [s for s in v.statements if s.citations]
        if cited:
            support.append(sum(_PARTIAL[s.supported] for s in cited) / len(cited))
        if v.statements:
            cited_share.append(len(cited) / len(v.statements))
    return {
        "answer_correctness": m(mean([scale(v.correctness) for v in verdicts])),
        "answer_completeness": m(mean([scale(v.completeness) for v in verdicts])),
        "faithfulness": m(mean([scale(v.faithfulness) for v in verdicts])),
        "answer_relevance": m(mean([scale(v.relevance) for v in verdicts])),
        "claims_supported_by_answer": m(mean(claim_scores)),
        "citation_support_rate": m(mean(support), "no cited statements"),
        "statements_with_citation": m(mean(cited_share), "judge found no statements"),
    }


def abstained_judge_metrics() -> dict[str, Metric]:
    """Convention for answerable items where the system abstained: nothing correct was said."""
    return {
        "answer_correctness": m(0.0),
        "answer_completeness": m(0.0),
        "faithfulness": m(None, "abstained (no statements to verify)"),
        "answer_relevance": m(None, "abstained"),
        "claims_supported_by_answer": m(0.0),
        "citation_support_rate": m(None, "abstained"),
        "statements_with_citation": m(None, "abstained"),
    }


def response_record(resp: Any) -> dict[str, Any]:
    return {
        "model": resp.model,
        "input_tokens": resp.input_tokens,
        "output_tokens": resp.output_tokens,
        "stop_reason": resp.stop_reason,
    }
