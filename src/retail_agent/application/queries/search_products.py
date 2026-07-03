from __future__ import annotations

from dataclasses import dataclass

from retail_agent.domain.policies import assert_unambiguous_match
from retail_agent.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory


@dataclass(frozen=True, slots=True)
class SearchProductsQuery:
    product_name: str | None = None
    color: str | None = None
    size: str | None = None


@dataclass(frozen=True, slots=True)
class ProductSearchResult:
    sku: str
    product_id: str
    product_name: str
    color: str | None
    size: str | None


@dataclass(frozen=True, slots=True)
class SearchProductsResult:
    matches: tuple[ProductSearchResult, ...]


class SearchProductsUseCase:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, query: SearchProductsQuery) -> SearchProductsResult:
        with self._uow_factory() as uow:
            variants = uow.products.search_variants(
                product_name=query.product_name,
                color=query.color,
                size=query.size,
            )
            matches = tuple(
                ProductSearchResult(
                    sku=variant.sku,
                    product_id=variant.product_id,
                    product_name=variant.product_name,
                    color=variant.color,
                    size=variant.size,
                )
                for variant in variants
            )
            return SearchProductsResult(matches=matches)


class ResolveProductSkuUseCase:
    """Resolve a single SKU or raise structured ambiguity/not-found errors."""

    def __init__(self, search: SearchProductsUseCase) -> None:
        self._search = search

    def execute(self, query: SearchProductsQuery) -> str:
        result = self._search.execute(query)
        query_label = " ".join(
            part
            for part in (query.product_name, query.color, query.size)
            if part
        )
        return assert_unambiguous_match(
            [match.sku for match in result.matches],
            query=query_label,
        )
