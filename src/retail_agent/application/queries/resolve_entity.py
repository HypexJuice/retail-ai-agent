from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from retail_agent.application.queries.search_products import (
    ResolveProductSkuUseCase,
    SearchProductsQuery,
    SearchProductsUseCase,
)
from retail_agent.domain.exceptions import AmbiguityError, ProductNotFoundError
from retail_agent.ports.unit_of_work import UnitOfWorkFactory

ResolveEntityType = Literal["customer", "product", "supplier"]


@dataclass(frozen=True, slots=True)
class ResolveEntityQuery:
    entity_type: ResolveEntityType
    name: str
    color: str | None = None
    size: str | None = None


@dataclass(frozen=True, slots=True)
class ResolveEntityResult:
    entity_type: str
    resolved: bool
    id: str | None = None
    label: str | None = None
    ambiguous: bool = False
    candidates: tuple[str, ...] = ()


class ResolveEntityUseCase:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        search_products: SearchProductsUseCase,
        resolve_product_sku: ResolveProductSkuUseCase,
    ) -> None:
        self._uow_factory = uow_factory
        self._search_products = search_products
        self._resolve_product_sku = resolve_product_sku

    def execute(self, query: ResolveEntityQuery) -> ResolveEntityResult:
        if query.entity_type == "customer":
            with self._uow_factory() as uow:
                customer_id = uow.customers.find_by_name(query.name)
            if customer_id is None:
                raise ProductNotFoundError(query.name)
            return ResolveEntityResult(
                entity_type="customer",
                resolved=True,
                id=customer_id,
                label=query.name,
            )

        if query.entity_type == "supplier":
            with self._uow_factory() as uow:
                supplier_id = uow.suppliers.find_by_name(query.name)
                if supplier_id is None:
                    raise ProductNotFoundError(query.name)
                label = uow.suppliers.get_name(supplier_id) or query.name
            return ResolveEntityResult(
                entity_type="supplier",
                resolved=True,
                id=supplier_id,
                label=label,
            )

        if query.entity_type == "product":
            search = self._search_products.execute(
                SearchProductsQuery(
                    product_name=query.name,
                    color=query.color,
                    size=query.size,
                )
            )
            if not search.matches:
                raise ProductNotFoundError(query.name)
            if len(search.matches) > 1:
                raise AmbiguityError([match.sku for match in search.matches])
            match = search.matches[0]
            return ResolveEntityResult(
                entity_type="product",
                resolved=True,
                id=match.sku,
                label=f"{match.product_name} ({match.sku})",
            )

        raise ValueError(f"Unknown entity_type: {query.entity_type}")
