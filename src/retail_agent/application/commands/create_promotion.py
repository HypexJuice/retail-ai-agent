from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import uuid4

from retail_agent.domain.events import PromotionCreated
from retail_agent.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory


@dataclass(frozen=True, slots=True)
class CreatePromotionCommand:
    description: str
    value: Decimal
    scope_type: str
    scope_ref: str
    start_date: date
    end_date: date
    promo_type: str = "percent_off"
    trace_id: str | None = None
    turn_id: str | None = None


@dataclass(frozen=True, slots=True)
class CreatePromotionResult:
    promo_id: str
    description: str
    value: Decimal
    scope_type: str
    scope_ref: str
    start_date: date
    end_date: date


class CreatePromotionUseCase:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, command: CreatePromotionCommand) -> CreatePromotionResult:
        trace_id = command.trace_id or str(uuid4())
        with self._uow_factory() as uow:
            return self._execute(command, uow, trace_id)

    def _execute(
        self,
        command: CreatePromotionCommand,
        uow: UnitOfWork,
        trace_id: str,
    ) -> CreatePromotionResult:
        promo_id = uow.promotions.next_promo_id()
        uow.promotions.create(
            promo_id=promo_id,
            description=command.description,
            promo_type=command.promo_type,
            value=command.value,
            scope_type=command.scope_type,
            scope_ref=command.scope_ref,
            start_date=command.start_date,
            end_date=command.end_date,
        )
        uow.events.append_promotion_created(
            PromotionCreated(
                promo_id=promo_id,
                description=command.description,
                scope_type=command.scope_type,
                scope_ref=command.scope_ref,
                value=command.value,
                start_date=command.start_date,
                end_date=command.end_date,
            ),
            trace_id=trace_id,
            turn_id=command.turn_id,
        )
        return CreatePromotionResult(
            promo_id=promo_id,
            description=command.description,
            value=command.value,
            scope_type=command.scope_type,
            scope_ref=command.scope_ref,
            start_date=command.start_date,
            end_date=command.end_date,
        )
