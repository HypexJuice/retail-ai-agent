from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from retail_agent.domain.events import ReturnProcessed
from retail_agent.domain.exceptions import ProductNotFoundError
from retail_agent.domain.policies import assert_return_allowed
from retail_agent.domain.pricing import refund_amount
from retail_agent.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory


@dataclass(frozen=True, slots=True)
class CreateReturnCommand:
    order_id: str
    sku: str
    quantity: int
    condition: Literal["good", "damaged"]
    return_date: date
    trace_id: str | None = None
    turn_id: str | None = None


@dataclass(frozen=True, slots=True)
class CreateReturnResult:
    return_id: str
    order_id: str
    sku: str
    quantity: int
    condition: str
    refund_amount: Decimal
    restocked: bool


class CreateReturnUseCase:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, command: CreateReturnCommand) -> CreateReturnResult:
        trace_id = command.trace_id or str(uuid4())
        with self._uow_factory() as uow:
            return self._execute(command, uow, trace_id)

    def _execute(
        self,
        command: CreateReturnCommand,
        uow: UnitOfWork,
        trace_id: str,
    ) -> CreateReturnResult:
        order = uow.orders.get_order(command.order_id)
        if order is None:
            raise ProductNotFoundError(command.order_id)

        line = uow.orders.get_line(command.order_id, command.sku)
        if line is None:
            raise ProductNotFoundError(command.sku)

        prior_returns = uow.returns.sum_returned_quantity(command.order_id, command.sku)
        assert_return_allowed(
            command.sku,
            command.quantity,
            line.quantity,
            prior_returns,
        )

        amount = refund_amount(line.unit_price, line.order_discount_pct, command.quantity)
        restocked = command.condition == "good"

        if restocked:
            uow.inventory.lock_and_get(command.sku)
            uow.inventory.increment(command.sku, command.quantity)

        return_id = uow.returns.next_return_id()
        uow.returns.create(
            return_id=return_id,
            return_date=command.return_date,
            order_id=command.order_id,
            sku=command.sku,
            quantity=command.quantity,
            condition=command.condition,
            refund_amount=amount,
        )

        event = ReturnProcessed(
            return_id=return_id,
            order_id=command.order_id,
            sku=command.sku,
            quantity=command.quantity,
            condition=command.condition,
            refund_amount=amount,
            restocked=restocked,
        )
        uow.events.append_return_processed(
            event,
            trace_id=trace_id,
            turn_id=command.turn_id,
        )

        return CreateReturnResult(
            return_id=return_id,
            order_id=command.order_id,
            sku=command.sku,
            quantity=command.quantity,
            condition=command.condition,
            refund_amount=amount,
            restocked=restocked,
        )
