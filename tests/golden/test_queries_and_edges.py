"""Golden tests for query tools and additional L1 edge cases."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import update

from retail_agent.adapters.persistence.models import InventoryLevel
from retail_agent.application.commands.create_promotion import CreatePromotionCommand
from retail_agent.application.commands.create_reorders import CreateReordersCommand
from retail_agent.application.commands.create_return import CreateReturnCommand
from retail_agent.application.commands.create_sale import CreateSaleCommand, SaleLineCommand
from retail_agent.application.queries.search_products import SearchProductsQuery
from retail_agent.domain.exceptions import ReturnQtyExceededError
from retail_agent.tools.queries import (
    QueryGetCustomerInput,
    QueryGetInventoryInput,
    QueryGetOrderInput,
)

REFERENCE_DATE = date(2026, 6, 19)


@pytest.mark.golden
def test_query_get_customer_sarah_chen(tool_registry, session_context) -> None:
    result = tool_registry.execute_raw(
        "query_get_customer",
        QueryGetCustomerInput(name="Sarah Chen").model_dump(),
        session=session_context,
        trace_id="golden-query",
        turn_id="turn-1",
    )
    assert result["ok"] is True
    assert result["data"]["customer_id"] == "C-001"


@pytest.mark.golden
def test_query_get_order_o1006(tool_registry, session_context) -> None:
    result = tool_registry.execute_raw(
        "query_get_order",
        QueryGetOrderInput(order_id="O-1006").model_dump(),
        session=session_context,
        trace_id="golden-query",
        turn_id="turn-1",
    )
    assert result["ok"] is True
    assert result["data"]["order_id"] == "O-1006"
    assert result["data"]["order_discount_pct"] == 10
    assert Decimal(result["data"]["total"]) == Decimal("124.20")
    skus = {line["sku"] for line in result["data"]["lines"]}
    assert skus == {"HOOD-NVY-L", "TOTE"}


@pytest.mark.golden
def test_query_get_inventory_tote_seed_level(tool_registry, session_context) -> None:
    result = tool_registry.execute_raw(
        "query_get_inventory",
        QueryGetInventoryInput(sku="TOTE").model_dump(),
        session=session_context,
        trace_id="golden-query",
        turn_id="turn-1",
    )
    assert result["ok"] is True
    assert result["data"]["on_hand_qty"] == 4


@pytest.mark.golden
def test_sale_with_order_discount(create_sale_use_case) -> None:
    result = create_sale_use_case.execute(
        CreateSaleCommand(
            items=(SaleLineCommand(sku="TOTE", quantity=1),),
            order_date=REFERENCE_DATE,
            payment_method="card",
            order_discount_pct=10,
        )
    )
    assert result.lines[0].unit_price == Decimal("18.00")
    assert result.lines[0].paid_unit_price == Decimal("16.20")
    assert result.total == Decimal("16.20")


@pytest.mark.golden
def test_promo_inactive_before_window(create_promotion_use_case, create_sale_use_case) -> None:
    create_promotion_use_case.execute(
        CreatePromotionCommand(
            description="Future Hoodie Sale",
            value=Decimal("20"),
            scope_type="product",
            scope_ref="P-HOOD",
            start_date=date(2026, 6, 20),
            end_date=date(2026, 6, 22),
        )
    )
    sale = create_sale_use_case.execute(
        CreateSaleCommand(
            items=(SaleLineCommand(sku="HOOD-GRY-M", quantity=1),),
            order_date=REFERENCE_DATE,
            payment_method="cash",
        )
    )
    assert sale.lines[0].unit_price == Decimal("60.00")
    assert sale.total == Decimal("60.00")


@pytest.mark.golden
def test_category_promo_on_apparel(create_promotion_use_case, create_sale_use_case) -> None:
    create_promotion_use_case.execute(
        CreatePromotionCommand(
            description="Apparel Sale",
            value=Decimal("20"),
            scope_type="category",
            scope_ref="apparel",
            start_date=REFERENCE_DATE,
            end_date=REFERENCE_DATE,
        )
    )
    sale = create_sale_use_case.execute(
        CreateSaleCommand(
            items=(SaleLineCommand(sku="TEE-BLU-M", quantity=1),),
            order_date=REFERENCE_DATE,
            payment_method="cash",
        )
    )
    assert sale.lines[0].unit_price == Decimal("20.00")
    assert sale.total == Decimal("20.00")


@pytest.mark.golden
def test_double_return_on_o1006_hoodie_rejected(create_return_use_case) -> None:
    create_return_use_case.execute(
        CreateReturnCommand(
            order_id="O-1006",
            sku="HOOD-NVY-L",
            quantity=1,
            condition="good",
            return_date=REFERENCE_DATE,
        )
    )
    with pytest.raises(ReturnQtyExceededError):
        create_return_use_case.execute(
            CreateReturnCommand(
                order_id="O-1006",
                sku="HOOD-NVY-L",
                quantity=1,
                condition="good",
                return_date=REFERENCE_DATE,
            )
        )


@pytest.mark.golden
def test_create_reorders_empty_when_stock_above_reorder_point(
    db_session,
    create_reorders_use_case,
) -> None:
    db_session.execute(
        update(InventoryLevel)
        .where(InventoryLevel.sku == "TOTE")
        .values(on_hand_qty=50)
    )
    db_session.flush()
    result = create_reorders_use_case.execute(
        CreateReordersCommand(order_date=REFERENCE_DATE)
    )
    assert result.purchase_orders == ()


@pytest.mark.golden
def test_prompt_3_customer_name_resolution(
    search_products_use_case,
    tool_registry,
    session_context,
) -> None:
    customer = tool_registry.execute_raw(
        "query_get_customer",
        QueryGetCustomerInput(name="Sarah Chen").model_dump(),
        session=session_context,
        trace_id="golden-prompt-3",
        turn_id="turn-1",
    )
    search = search_products_use_case.execute(
        SearchProductsQuery(product_name="hoodie", size="medium")
    )
    assert customer["data"]["customer_id"] == "C-001"
    assert len(search.matches) == 2
