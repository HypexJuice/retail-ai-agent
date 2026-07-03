from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from retail_agent.application.commands.create_promotion import CreatePromotionCommand
from retail_agent.application.commands.create_reorders import CreateReordersCommand
from retail_agent.application.commands.create_return import CreateReturnCommand
from retail_agent.application.commands.create_sale import CreateSaleCommand, SaleLineCommand
from retail_agent.application.commands.receive_purchase_order import (
    ReceivePurchaseOrderCommand,
)
from retail_agent.application.queries.search_products import SearchProductsQuery
from retail_agent.application.queries.stockout_risk import StockoutRiskQuery
from retail_agent.application.queries.top_products_by_margin import TopProductsByMarginQuery
from retail_agent.domain.exceptions import AmbiguityError, InsufficientStockError

REFERENCE_DATE = date(2026, 6, 19)
MAY_START = date(2026, 5, 1)
MAY_END = date(2026, 5, 31)


@pytest.mark.golden
def test_prompt_2_ten_totes_insufficient_stock(
    create_sale_use_case,
    inventory_qty,
) -> None:
    before = inventory_qty("TOTE")
    with pytest.raises(InsufficientStockError) as exc_info:
        create_sale_use_case.execute(
            CreateSaleCommand(
                items=(SaleLineCommand(sku="TOTE", quantity=10),),
                order_date=REFERENCE_DATE,
                payment_method="cash",
            )
        )
    assert exc_info.value.sku == "TOTE"
    assert exc_info.value.requested == 10
    assert exc_info.value.available == 4
    assert inventory_qty("TOTE") == before


@pytest.mark.golden
def test_prompt_3_hoodie_medium_for_sarah_chen_is_ambiguous(
    search_products_use_case,
    resolve_product_sku_use_case,
    create_sale_use_case,
) -> None:
    search = search_products_use_case.execute(
        SearchProductsQuery(product_name="hoodie", size="medium")
    )
    assert {match.sku for match in search.matches} == {"HOOD-GRY-M", "HOOD-NVY-M"}

    with pytest.raises(AmbiguityError) as exc_info:
        resolve_product_sku_use_case.execute(
            SearchProductsQuery(product_name="hoodie", size="medium")
        )
    assert set(exc_info.value.candidates) == {"HOOD-GRY-M", "HOOD-NVY-M"}

    sale = create_sale_use_case.execute(
        CreateSaleCommand(
            items=(SaleLineCommand(sku="HOOD-GRY-M", quantity=1),),
            order_date=REFERENCE_DATE,
            payment_method="cash",
            customer_id="C-001",
        )
    )
    assert sale.customer_id == "C-001"
    assert sale.total == Decimal("60.00")


@pytest.mark.golden
def test_prompt_4_reorder_tote_from_northwind(create_reorders_use_case) -> None:
    result = create_reorders_use_case.execute(
        CreateReordersCommand(order_date=REFERENCE_DATE)
    )
    assert len(result.purchase_orders) == 1
    po = result.purchase_orders[0]
    assert po.product_id == "P-TOTE"
    assert po.supplier_id == "SUP-NW"
    assert po.qty_ordered == 50
    assert po.unit_cost == Decimal("7.00")


@pytest.mark.golden
def test_prompt_5_receive_partial_tote_po(
    create_reorders_use_case,
    receive_purchase_order_use_case,
    inventory_qty,
) -> None:
    before = inventory_qty("TOTE")
    reorders = create_reorders_use_case.execute(
        CreateReordersCommand(order_date=REFERENCE_DATE)
    )
    po_id = reorders.purchase_orders[0].po_id

    received = receive_purchase_order_use_case.execute(
        ReceivePurchaseOrderCommand(
            po_id=po_id,
            quantity_received=40,
            receive_date=REFERENCE_DATE,
        )
    )
    assert received.qty_received_total == 40
    assert received.qty_ordered == 50
    assert received.status == "open"
    assert inventory_qty("TOTE") == before + 40


@pytest.mark.golden
def test_prompt_6_return_remaining_hoodie_from_o1006(
    create_return_use_case,
    inventory_qty,
) -> None:
    before = inventory_qty("HOOD-NVY-L")
    result = create_return_use_case.execute(
        CreateReturnCommand(
            order_id="O-1006",
            sku="HOOD-NVY-L",
            quantity=1,
            condition="good",
            return_date=REFERENCE_DATE,
        )
    )
    assert result.refund_amount == Decimal("54.00")
    assert result.restocked is True
    assert inventory_qty("HOOD-NVY-L") == before + 1


@pytest.mark.golden
def test_prompt_7_return_damaged_tote_from_o1006(
    create_return_use_case,
    inventory_qty,
) -> None:
    before = inventory_qty("TOTE")
    result = create_return_use_case.execute(
        CreateReturnCommand(
            order_id="O-1006",
            sku="TOTE",
            quantity=1,
            condition="damaged",
            return_date=REFERENCE_DATE,
        )
    )
    assert result.refund_amount == Decimal("16.20")
    assert result.restocked is False
    assert inventory_qty("TOTE") == before


@pytest.mark.golden
def test_prompt_8_hoodie_promo_then_sale(
    create_promotion_use_case,
    create_sale_use_case,
) -> None:
    create_promotion_use_case.execute(
        CreatePromotionCommand(
            description="Summer Hoodie Sale",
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
            order_date=date(2026, 6, 21),
            payment_method="cash",
        )
    )
    assert sale.lines[0].unit_price == Decimal("48.00")
    assert sale.total == Decimal("48.00")


@pytest.mark.golden
def test_prompt_9_top_five_margin_last_month(top_products_by_margin_use_case) -> None:
    result = top_products_by_margin_use_case.execute(
        TopProductsByMarginQuery(
            period_start=MAY_START,
            period_end=MAY_END,
            limit=5,
        )
    )
    assert len(result.products) == 5
    assert [row.product_id for row in result.products] == [
        "P-TEE",
        "P-HOOD",
        "P-SOCK",
        "P-TOTE",
        "P-MUG",
    ]
    assert [row.margin for row in result.products] == [
        Decimal("420.00"),
        Decimal("282.00"),
        Decimal("120.00"),
        Decimal("108.20"),
        Decimal("70.00"),
    ]


@pytest.mark.golden
def test_prompt_10_stockout_risk_only_tote(stockout_risk_use_case) -> None:
    result = stockout_risk_use_case.execute(
        StockoutRiskQuery(
            velocity_start=MAY_START,
            velocity_end=MAY_END,
        )
    )
    assert len(result.products) == 1
    tote = result.products[0]
    assert tote.product_id == "P-TOTE"
    assert tote.total_on_hand == 4
    assert tote.days_of_cover == Decimal("12.00")
