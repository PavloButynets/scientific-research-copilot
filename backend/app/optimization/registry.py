"""Strategy registry - the single place where strategies are discovered by name."""

from app.optimization.base import ContextStrategy
from app.optimization.budgeted_top_k import BudgetedTopKStrategy
from app.optimization.mmr import MMRStrategy
from app.optimization.sa_bcrag import SABCRAGStrategy
from app.optimization.sa_bcrag_v2 import SABCRAGv2Strategy
from app.optimization.top_k import TopKStrategy

_STRATEGIES: dict[str, type[ContextStrategy]] = {
    s.name: s for s in (TopKStrategy, BudgetedTopKStrategy, MMRStrategy, SABCRAGStrategy, SABCRAGv2Strategy)
}


def get_strategy(name: str) -> ContextStrategy:
    try:
        return _STRATEGIES[name]()
    except KeyError as exc:
        raise KeyError(f"unknown strategy '{name}'; available: {sorted(_STRATEGIES)}") from exc


def list_strategies() -> list[type[ContextStrategy]]:
    return list(_STRATEGIES.values())


def strategy_names() -> list[str]:
    return list(_STRATEGIES)
