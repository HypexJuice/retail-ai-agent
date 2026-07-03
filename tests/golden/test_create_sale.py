from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from retail_agent.adapters.persistence.models import DomainEvent, InventoryLevel
from retail_agent.application.commands.create_sale import (
    CreateSaleCommand,
    CreateSaleUseCase,
    SaleLineCommand,
)


REFERENCE_DATE = date(2026, 6, 19)


@pytest.mark.golden
def test_prompt_1_ring_up_two_tees_and_one_tote(
    create_sale_use_case: CreateSaleUseCase,
    inventory_qty,
    db_session,
) -> None:
    tee_before = inventory_qty("TEE-BLU-M")
    tote_before = inventory_qty("TOTE")

    result = create_sale_use_case.execute(
        CreateSaleCommand(
            items=(
                SaleLineCommand(sku="TEE-BLU-M", quantity=2),
                SaleLineCommand(sku="TOTE", quantity=1),
            ),
            order_date=REFERENCE_DATE,
            payment_method="cash",
            customer_id=None,
            order_discount_pct=0,
            trace_id="golden-prompt-1",
        )
    )

    assert result.order_id == "O-1016"
    assert result.total == Decimal("68.00")
    assert result.payment_method == "cash"
    assert result.customer_id is None
    assert len(result.lines) == 2

    tee_line = next(line for line in result.lines if line.sku == "TEE-BLU-M")
    tote_line = next(line for line in result.lines if line.sku == "TOTE")
    assert tee_line.quantity == 2
    assert tee_line.unit_price == Decimal("25.00")
    assert tee_line.line_total == Decimal("50.00")
    assert tote_line.quantity == 1
    assert tote_line.unit_price == Decimal("18.00")
    assert tote_line.line_total == Decimal("18.00")

    tee_after = db_session.scalar(
        select(InventoryLevel.on_hand_qty).where(InventoryLevel.sku == "TEE-BLU-M")
    )
    tote_after = db_session.scalar(
        select(InventoryLevel.on_hand_qty).where(InventoryLevel.sku == "TOTE")
    )
    assert tee_before - tee_after == 2
    assert tote_before - tote_after == 1

    event = db_session.scalar(
        select(DomainEvent)
        .where(
            DomainEvent.event_type == "SaleCreated",
            DomainEvent.aggregate_id == result.order_id,
        )
        .order_by(DomainEvent.id.desc())
    )
    assert event is not None
    assert event.trace_id == "golden-prompt-1"
    assert event.payload["total"] == "68.00"
