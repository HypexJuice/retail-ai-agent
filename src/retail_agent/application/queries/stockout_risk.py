from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from retail_agent.domain.analytics import VariantInventoryFact, assess_stockout_risk
from retail_agent.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory


@dataclass(frozen=True, slots=True)
class StockoutRiskQuery:
    velocity_start: date
    velocity_end: date
    min_days_of_cover: int = 14


@dataclass(frozen=True, slots=True)
class StockoutRiskResultRow:
    product_id: str
    product_name: str
    total_on_hand: int
    reorder_point: int
    units_sold_window: int
    days_of_cover: Decimal | None


@dataclass(frozen=True, slots=True)
class StockoutRiskResult:
    products: tuple[StockoutRiskResultRow, ...]


class StockoutRiskUseCase:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, query: StockoutRiskQuery) -> StockoutRiskResult:
        with self._uow_factory() as uow:
            inventory = uow.inventory.list_all()
            velocity = uow.analytics.list_sales_velocity(
                query.velocity_start,
                query.velocity_end,
            )
            inventory_facts = [
                VariantInventoryFact(
                    sku=row.sku,
                    product_id=row.product_id,
                    product_name=row.product_name,
                    on_hand_qty=row.on_hand_qty,
                    reorder_point=row.reorder_point,
                )
                for row in inventory
            ]
            flagged = assess_stockout_risk(
                inventory_facts,
                velocity,
                min_days_of_cover=query.min_days_of_cover,
            )
            products = tuple(
                StockoutRiskResultRow(
                    product_id=row.product_id,
                    product_name=row.product_name,
                    total_on_hand=row.total_on_hand,
                    reorder_point=row.reorder_point,
                    units_sold_window=row.units_sold_window,
                    days_of_cover=row.days_of_cover,
                )
                for row in flagged
            )
            return StockoutRiskResult(products=products)
