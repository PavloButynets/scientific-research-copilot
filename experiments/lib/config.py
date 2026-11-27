"""Experiment configuration (JSON). Every experimental parameter lives here, not in code.

The *pre-registration* part (primary metrics with their direction, the main budget and the decision
rule) must be fixed before results are inspected; ``config.json`` is copied into every run directory
and its hash is recorded in the manifest so later edits are detectable.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.optimization.registry import strategy_names


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Arm(_Strict):
    """One experimental condition: a registered strategy with fixed parameters."""

    name: str = Field(pattern=r"^[a-z0-9_\-]+$")
    strategy: str
    params: dict[str, Any] = Field(default_factory=dict)
    role: Literal["target", "baseline", "ablation", "sensitivity"]
    description: str = ""

    @model_validator(mode="after")
    def _known(self) -> Arm:
        if self.strategy not in strategy_names():
            raise ValueError(f"arm {self.name}: unknown strategy {self.strategy!r} (available: {strategy_names()})")
        return self


class MetricSpec(_Strict):
    name: str
    direction: Literal["higher", "lower"]
    kind: Literal["continuous", "binary"] = "continuous"
    level: Literal["context", "answer", "citation", "judge", "efficiency", "human"]
    objective_aligned: bool = Field(
        default=False,
        description="the metric is (close to) a term SA-BCRAG optimizes; a gain is a manipulation check, "
        "not evidence of better context, and cannot alone support the hypothesis",
    )
    note: str = ""


class LLMConfig(_Strict):
    enabled: bool = False
    provider: Literal["anthropic", "openai-compatible"] = "anthropic"
    model: str = "claude-sonnet-5-5"
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    max_tokens: int = Field(default=1024, ge=16)
    base_url: str | None = None  # openai-compatible only
    timeout_s: float = 120.0
    repeats: int = Field(default=1, ge=1, le=10)
    input_price_per_mtok: float = 0.0
    output_price_per_mtok: float = 0.0


class StatisticsConfig(_Strict):
    alpha: float = Field(default=0.05, gt=0, lt=1)
    correction: Literal["holm", "none"] = "holm"
    bootstrap: int = Field(default=5000, ge=200)
    cluster_bootstrap: bool = True
    min_pairs_for_claims: int = Field(default=30, ge=1)


class ExperimentConfig(_Strict):
    name: str = Field(pattern=r"^[a-z0-9_\-]+$")
    description: str = ""
    seed: int = 42
    target_arm: str
    arms: list[Arm] = Field(min_length=2)
    budgets: list[int] = Field(min_length=1)
    main_budget: int = Field(description="pre-registered budget for the primary (confirmatory) tests")
    pool_size: int = Field(default=40, ge=1, le=200)
    matching: dict[str, float] = Field(default_factory=lambda: {"containment": 0.6, "page_tolerance": 0})
    generation: LLMConfig = Field(default_factory=LLMConfig)
    judge: LLMConfig = Field(default_factory=LLMConfig)
    primary_metrics: list[MetricSpec] = Field(min_length=1)
    secondary_metrics: list[MetricSpec] = Field(default_factory=list)
    statistics: StatisticsConfig = Field(default_factory=StatisticsConfig)

    @model_validator(mode="after")
    def _consistent(self) -> ExperimentConfig:
        names = [a.name for a in self.arms]
        if len(names) != len(set(names)):
            raise ValueError("arm names must be unique")
        if self.target_arm not in names:
            raise ValueError(f"target_arm {self.target_arm!r} is not an arm")
        if any(b <= 0 for b in self.budgets) or len(set(self.budgets)) != len(self.budgets):
            raise ValueError("budgets must be positive and unique")
        if self.main_budget not in self.budgets:
            raise ValueError("main_budget must be one of the budgets")
        metric_names = [m.name for m in self.primary_metrics + self.secondary_metrics]
        if len(metric_names) != len(set(metric_names)):
            raise ValueError("a metric may be listed only once (primary or secondary)")
        return self

    @property
    def target(self) -> Arm:
        return next(a for a in self.arms if a.name == self.target_arm)

    def arms_with_role(self, role: str) -> list[Arm]:
        return [a for a in self.arms if a.role == role]

    def metric_spec(self, name: str) -> MetricSpec | None:
        return next((m for m in self.primary_metrics + self.secondary_metrics if m.name == name), None)


def load_config(path: Path, overrides: dict[str, Any] | None = None) -> ExperimentConfig:
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw.update({k: v for k, v in (overrides or {}).items() if v is not None})
    return ExperimentConfig.model_validate(raw)


def config_hash(cfg: ExperimentConfig) -> str:
    return hashlib.sha256(json.dumps(cfg.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()
