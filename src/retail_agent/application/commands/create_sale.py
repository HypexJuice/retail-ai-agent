from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from retail_agent.domain.events import SaleCreated, SaleLineSnapshot
from retail_agent.domain.exceptions import ProductNotFoundError
from retail_agent.domain.policies import assert_sufficient_stock
from retail_agent.domain.pricing import (
    paid_unit_price,
    resolve_promotional_unit_price,
    round_half_up,
)
from retail_agent.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory


@dataclass(frozen=True, slots=True)
class SaleLineCommand:
    sku: str
    quantity: int


@dataclass(frozen=True, slots=True)
class CreateSaleCommand:
    items: tuple[SaleLineCommand, ...]
    order_date: date
    payment_method: Literal["cash", "card"]
    customer_id: str | None = None
    order_discount_pct: int = 0
    trace_id: str | None = None
    turn_id: str | None = None


@dataclass(frozen=True, slots=True)
class SaleLineResult:
    sku: str
    quantity: int
    unit_price: Decimal
    paid_unit_price: Decimal
    line_total: Decimal


@dataclass(frozen=True, slots=True)
class CreateSaleResult:
    order_id: str
    order_date: date
    payment_method: str
    customer_id: str | None
    order_discount_pct: int
    lines: tuple[SaleLineResult, ...]
    total: Decimal


class CreateSaleUseCase:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, command: CreateSaleCommand) -> CreateSaleResult:
        if not command.items:
            raise ValueError("Sale must include at least one line item")

        trace_id = command.trace_id or str(uuid4())

        with self._uow_factory() as uow:
            return self._execute(command, uow, trace_id)

    def _execute(
        self,
        command: CreateSaleCommand,
        uow: UnitOfWork,
        trace_id: str,
    ) -> CreateSaleResult:
        promotions = uow.promotions.list_for_date(command.order_date)

        priced_lines: list[tuple[SaleLineCommand, Decimal]] = []
        for item in command.items:
            product = uow.products.get_product_ref(item.sku)
            if product is None:
                raise ProductNotFoundError(item.sku)
            unit_price = resolve_promotional_unit_price(
                product,
                command.order_date,
                promotions,
            )
            priced_lines.append((item, unit_price))

        skus = sorted({item.sku for item, _ in priced_lines})
        locked_stock = {sku: uow.inventory.lock_and_get(sku) for sku in skus}

        for item, _ in priced_lines:
            assert_sufficient_stock(
                item.sku,
                item.quantity,
                locked_stock[item.sku],
            )

        for item, _ in priced_lines:
            uow.inventory.decrement(item.sku, item.quantity)
            locked_stock[item.sku] -= item.quantity

        order_id = uow.orders.next_order_id()
        order_lines: list[tuple[str, int, Decimal]] = []
        result_lines: list[SaleLineResult] = []
        event_lines: list[SaleLineSnapshot] = []
        total = Decimal("0.00")

        for item, unit_price in priced_lines:
            paid = paid_unit_price(unit_price, command.order_discount_pct)
            line_total = round_half_up(paid * item.quantity)
            total += line_total
            order_lines.append((item.sku, item.quantity, unit_price))
            result_lines.append(
                SaleLineResult(
                    sku=item.sku,
                    quantity=item.quantity,
                    unit_price=unit_price,
                    paid_unit_price=paid,
                    line_total=line_total,
                )
            )
            event_lines.append(
                SaleLineSnapshot(
                    sku=item.sku,
                    quantity=item.quantity,
                    unit_price=unit_price,
                    line_total=line_total,
                )
            )

        uow.orders.create(
            order_id=order_id,
            order_date=command.order_date,
            customer_id=command.customer_id,
            order_discount_pct=command.order_discount_pct,
            payment_method=command.payment_method,
            lines=order_lines,
        )

        event = SaleCreated(
            order_id=order_id,
            order_date=command.order_date,
            customer_id=command.customer_id,
            payment_method=command.payment_method,
            order_discount_pct=command.order_discount_pct,
            lines=tuple(event_lines),
            total=total,
        )
        uow.events.append_sale_created(
            event,
            trace_id=trace_id,
            turn_id=command.turn_id,
        )

        return CreateSaleResult(
            order_id=order_id,
            order_date=command.order_date,
            payment_method=command.payment_method,
            customer_id=command.customer_id,
            order_discount_pct=command.order_discount_pct,
            lines=tuple(result_lines),
            total=total,
        )
