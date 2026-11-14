from __future__ import annotations

from abc import ABC, abstractmethod

from app.publications.types import PublicationRecord, SearchFilters, SearchPage


class PublicationProvider(ABC):
    name: str

    @abstractmethod
    async def search(self, query: str, page: int, per_page: int, filters: SearchFilters) -> SearchPage: ...

    @abstractmethod
    async def get(self, external_id: str) -> PublicationRecord: ...


def get_provider(name: str) -> PublicationProvider:
    from app.publications.openalex import OpenAlexProvider
    from app.publications.semantic_scholar import SemanticScholarProvider

    providers: dict[str, type[PublicationProvider]] = {
        "openalex": OpenAlexProvider,
        "semantic_scholar": SemanticScholarProvider,
    }
    if name not in providers:
        from app.core.errors import ValidationAppError

        raise ValidationAppError(f"Unknown provider '{name}'", details={"available": list(providers)})
    return providers[name]()
