"""Common interface for budget-constrained context selection strategies.

A strategy receives a pool of retrieved candidate chunks and a token budget B
and returns an ordered subset S with  sum(token_count(c) for c in S) <= B.
Strategies are pure functions of (request, config): no I/O, no randomness, so
results are reproducible and unit-testable in isolation.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np
from numpy.typing import NDArray


class BudgetViolationError(RuntimeError):
    """Raised when a strategy returns a selection exceeding the token budget."""


class InvalidRequestError(ValueError):
    """Raised for malformed optimization requests (negative budget, bad candidates...)."""


@dataclass(frozen=True)
class Candidate:
    chunk_id: str
    text: str
    token_count: int
    relevance: float
    document_id: str = ""
    section: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    embedding: NDArray[np.float32] | None = field(default=None, compare=False, repr=False)
    metadata: dict[str, Any] = field(default_factory=dict, compare=False)


@dataclass
class OptimizationRequest:
    query: str
    candidates: list[Candidate]
    budget: int
    query_embedding: NDArray[np.float32] | None = None
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class SelectionStep:
    step: int
    chunk_id: str
    token_count: int
    cumulative_tokens: int
    marginal_gain: float
    gain_per_token: float
    components: dict[str, float] = field(default_factory=dict)


@dataclass
class RejectedCandidate:
    chunk_id: str
    reason: str  # over_budget | non_positive_gain | below_min_tokens | not_in_top_k | excluded_section
    detail: dict[str, float] = field(default_factory=dict)


@dataclass
class OptimizationResult:
    strategy: str
    budget: int
    selected: list[Candidate]
    steps: list[SelectionStep]
    rejected: list[RejectedCandidate]
    objective_value: float | None = None
    params: dict[str, Any] = field(default_factory=dict)
    runtime_ms: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return sum(c.token_count for c in self.selected)

    @property
    def selected_ids(self) -> list[str]:
        return [c.chunk_id for c in self.selected]

    @property
    def budget_utilization(self) -> float:
        return self.total_tokens / self.budget if self.budget > 0 else 0.0


def relevance_order(candidates: list[Candidate]) -> list[Candidate]:
    """Deterministic order: relevance desc, then chunk_id asc as tie-breaker."""
    return sorted(candidates, key=lambda c: (-c.relevance, c.chunk_id))


class ContextStrategy(ABC):
    name: ClassVar[str]
    label: ClassVar[str]
    description: ClassVar[str]
    default_params: ClassVar[dict[str, Any]] = {}
    param_specs: ClassVar[list[dict[str, Any]]] = []

    def resolve_params(self, overrides: dict[str, Any] | None) -> dict[str, Any]:
        params = dict(self.default_params)
        for key, value in (overrides or {}).items():
            if key in params and value is not None:
                params[key] = type(params[key])(value) if not isinstance(params[key], dict) else value
        return params

    def run(self, request: OptimizationRequest) -> OptimizationResult:
        validate_request(request)
        params = self.resolve_params(request.params)
        t0 = time.perf_counter()
        result = self._select(request, params)
        result.runtime_ms = (time.perf_counter() - t0) * 1000.0
        result.params = params
        validate_result(result)
        return result

    @abstractmethod
    def _select(self, request: OptimizationRequest, params: dict[str, Any]) -> OptimizationResult: ...


def validate_request(request: OptimizationRequest) -> None:
    if request.budget < 0:
        raise InvalidRequestError("budget must be non-negative")
    seen: set[str] = set()
    for c in request.candidates:
        if c.token_count < 0:
            raise InvalidRequestError(f"candidate {c.chunk_id} has negative token_count")
        if not np.isfinite(c.relevance):
            raise InvalidRequestError(f"candidate {c.chunk_id} has non-finite relevance")
        if c.chunk_id in seen:
            raise InvalidRequestError(f"duplicate candidate id {c.chunk_id}")
        seen.add(c.chunk_id)


def validate_result(result: OptimizationResult) -> None:
    """Strict post-condition checks shared by every strategy."""
    if result.total_tokens > result.budget:
        raise BudgetViolationError(
            f"{result.strategy} selected {result.total_tokens} tokens for budget {result.budget}"
        )
    ids = result.selected_ids
    if len(ids) != len(set(ids)):
        raise BudgetViolationError(f"{result.strategy} selected duplicate chunks")
