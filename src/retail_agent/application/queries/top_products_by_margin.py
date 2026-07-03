from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from retail_agent.domain.analytics import compute_product_margins
from retail_agent.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory


@dataclass(frozen=True, slots=True)
class TopProductsByMarginQuery:
    period_start: date
    period_end: date
    limit: int = 5


@dataclass(frozen=True, slots=True)
class ProductMarginResult:
    rank: int
    product_id: str
    product_name: str
    revenue: Decimal
    cogs: Decimal
    margin: Decimal


@dataclass(frozen=True, slots=True)
class TopProductsByMarginResult:
    products: tuple[ProductMarginResult, ...]


class TopProductsByMarginUseCase:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, query: TopProductsByMarginQuery) -> TopProductsByMarginResult:
        with self._uow_factory() as uow:
            order_lines = uow.orders.list_lines_in_period(
                query.period_start,
                query.period_end,
            )
            returns = uow.returns.list_in_period(
                query.period_start,
                query.period_end,
            )
            ranked = compute_product_margins(
                order_lines,
                returns,
                period_start=query.period_start,
                period_end=query.period_end,
            )[: query.limit]
            products = tuple(
                ProductMarginResult(
                    rank=index,
                    product_id=row.product_id,
                    product_name=row.product_name,
                    revenue=row.revenue,
                    cogs=row.cogs,
                    margin=row.margin,
                )
                for index, row in enumerate(ranked, start=1)
            )
            return TopProductsByMarginResult(products=products)
