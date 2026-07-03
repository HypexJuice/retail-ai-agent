from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from retail_agent.domain.dates import WALK_IN_KEY
from retail_agent.ports.unit_of_work import UnitOfWorkFactory

ListEntity = Literal["orders", "order_lines", "returns", "purchase_orders"]


@dataclass(frozen=True, slots=True)
class RunListQuery:
    entity: ListEntity
    period_start: date | None = None
    period_end: date | None = None
    customer_id: str | None = None
    customer_name: str | None = None
    product_id: str | None = None
    supplier_id: str | None = None
    order_id: str | None = None
    status: str | None = None
    limit: int = 20


@dataclass(frozen=True, slots=True)
class RunListResult:
    rows: tuple[dict[str, Any], ...]


class RunListUseCase:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, query: RunListQuery) -> RunListResult:
        with self._uow_factory() as uow:
            customer_id = query.customer_id
            if customer_id is None and query.customer_name:
                customer_id = uow.customers.find_by_name(query.customer_name)

            if query.entity == "orders":
                rows = uow.orders.list_order_summaries(
                    start=query.period_start,
                    end=query.period_end,
                    customer_id=customer_id,
                    order_id=query.order_id,
                    limit=query.limit,
                )
                payload = [
                    {
                        "order_id": row.order_id,
                        "order_date": row.order_date.isoformat(),
                        "customer_id": row.customer_id,
                        "customer_name": row.customer_name,
                        "payment_method": row.payment_method,
                        "total": str(row.total),
                    }
                    for row in rows
                ]
            elif query.entity == "order_lines":
                rows = uow.orders.list_line_summaries(
                    start=query.period_start,
                    end=query.period_end,
                    customer_id=customer_id,
                    product_id=query.product_id,
                    order_id=query.order_id,
                    limit=query.limit,
                )
                payload = [
                    {
                        "order_id": row.order_id,
                        "order_date": row.order_date.isoformat(),
                        "sku": row.sku,
                        "product_id": row.product_id,
                        "product_name": row.product_name,
                        "quantity": row.quantity,
                        "line_total": str(row.line_total),
                        "customer_id": row.customer_id,
                    }
                    for row in rows
                ]
            elif query.entity == "returns":
                rows = uow.returns.list_return_records(
                    start=query.period_start,
                    end=query.period_end,
                    order_id=query.order_id,
                    customer_id=customer_id,
                    limit=query.limit,
                )
                payload = [
                    {
                        "return_id": row.return_id,
                        "return_date": row.return_date.isoformat(),
                        "order_id": row.order_id,
                        "sku": row.sku,
                        "product_name": row.product_name,
                        "quantity": row.quantity,
                        "condition": row.condition,
                        "refund_amount": str(row.refund_amount),
                        "customer_id": row.customer_id,
                    }
                    for row in rows
                ]
            elif query.entity == "purchase_orders":
                rows = uow.purchase_orders.list_summaries(
                    start=query.period_start,
                    end=query.period_end,
                    supplier_id=query.supplier_id,
                    status=query.status,
                    limit=query.limit,
                )
                payload = [
                    {
                        "po_id": row.po_id,
                        "supplier_id": row.supplier_id,
                        "supplier_name": row.supplier_name,
                        "product_id": row.product_id,
                        "product_name": row.product_name,
                        "qty_ordered": row.qty_ordered,
                        "qty_received": row.qty_received,
                        "status": row.status,
                        "order_date": row.order_date.isoformat(),
                    }
                    for row in rows
                ]
            else:
                raise ValueError(f"Unknown entity: {query.entity}")

            return RunListResult(rows=tuple(payload))
