from __future__ import annotations

import pytest

from retail_agent.tools.registry import ToolRegistry


@pytest.mark.golden
def test_promotion_scope_resolves_hoodie_alias(
    tool_registry: ToolRegistry,
    session_context,
) -> None:
    payload = tool_registry.execute_raw(
        "cmd_create_promotion",
        {
            "description": "Summer Hoodie Sale",
            "value": "20",
            "scope_type": "product",
            "scope_ref": "hoodie",
            "start_date": "2026-06-20",
            "end_date": "2026-06-22",
            "promo_type": "percent_off",
        },
        session=session_context,
        trace_id="promo-scope-test",
        turn_id="turn-1",
    )
    assert payload["ok"] is True
    assert payload["data"]["scope_ref"] == "P-HOOD"


@pytest.mark.golden
def test_hoodie_promo_then_sale_charges_discounted_price(
    tool_registry: ToolRegistry,
    session_context,
) -> None:
    promo = tool_registry.execute_raw(
        "cmd_create_promotion",
        {
            "description": "Summer Hoodie Sale",
            "value": "20",
            "scope_type": "product",
            "scope_ref": "hoodie",
            "start_date": "2026-06-20",
            "end_date": "2026-06-22",
            "promo_type": "percent_off",
        },
        session=session_context,
        trace_id="promo-scope-test",
        turn_id="turn-1",
    )
    assert promo["ok"] is True

    sale = tool_registry.execute_raw(
        "cmd_create_sale",
        {
            "items": [{"sku": "HOOD-GRY-M", "quantity": 1}],
            "order_date": "2026-06-21",
            "payment_method": "cash",
            "customer_id": None,
            "customer_name": None,
            "order_discount_pct": 0,
        },
        session=session_context,
        trace_id="promo-scope-test",
        turn_id="turn-1",
    )
    assert sale["ok"] is True
    assert sale["data"]["total"] == "48.00"
    assert sale["data"]["lines"][0]["paid_unit_price"] == "48.00"
