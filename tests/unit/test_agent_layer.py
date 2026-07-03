from __future__ import annotations

from datetime import date

import pytest

from retail_agent.adapters.openai_planner import ScriptPlanner
from retail_agent.orchestration.orchestrator import Orchestrator
from retail_agent.orchestration.session import SessionContext
from retail_agent.tools.commands import CmdCreateSaleInput
from retail_agent.tools.policy_gate import PolicyGate
from retail_agent.tools.registry import pydantic_to_openai_tool

REFERENCE_DATE = date(2026, 6, 19)


def test_openai_tool_schemas_are_strict() -> None:
    tool = pydantic_to_openai_tool(
        CmdCreateSaleInput,
        name="cmd_create_sale",
        description="Create a sale",
    )
    assert tool["function"]["strict"] is True
    assert tool["function"]["parameters"]["additionalProperties"] is False
    assert "items" in tool["function"]["parameters"]["required"]


def test_policy_gate_maps_insufficient_stock() -> None:
    from retail_agent.domain.exceptions import InsufficientStockError

    gate = PolicyGate()
    error = gate.format_error(InsufficientStockError("TOTE", 10, 4))
    assert error.code == "INSUFFICIENT_STOCK"
    assert error.details["available"] == 4
    assert error.to_tool_payload()["ok"] is False


def test_session_resolves_last_order_id() -> None:
    session = SessionContext(reference_date=REFERENCE_DATE, last_order_id="O-1016")
    assert session.resolve_order_id("last") == "O-1016"
    assert session.resolve_order_id("that") == "O-1016"


@pytest.mark.golden
def test_orchestrator_runs_scripted_sale(tool_registry, session_context) -> None:
    planner = ScriptPlanner(
        [
            ScriptPlanner.tool_step(
                "cmd_create_sale",
                {
                    "items": [
                        {"sku": "TEE-BLU-M", "quantity": 2},
                        {"sku": "TOTE", "quantity": 1},
                    ],
                    "order_date": REFERENCE_DATE.isoformat(),
                    "payment_method": "cash",
                    "customer_id": None,
                    "customer_name": None,
                    "order_discount_pct": 0,
                },
            ),
            ScriptPlanner.text_step(""),
        ]
    )
    orchestrator = Orchestrator(planner=planner, registry=tool_registry)
    result = orchestrator.run_turn(
        "Ring up two Classic Tees, Blue Medium, and one Canvas Tote.",
        session=session_context,
    )
    assert result.session.last_order_id == "O-1016"
    assert "$68.00" in result.response
    assert "cmd_create_sale" in result.tool_calls_executed


@pytest.mark.golden
def test_orchestrator_completes_sequential_writes_in_one_turn(
    tool_registry,
    session_context,
) -> None:
    """Live LLM often calls promo then sale in separate planner rounds."""
    planner = ScriptPlanner(
        [
            ScriptPlanner.tool_step(
                "cmd_create_promotion",
                {
                    "description": "Summer Hoodie Sale",
                    "value": "20",
                    "scope_type": "product",
                    "scope_ref": "P-HOOD",
                    "start_date": "2026-06-20",
                    "end_date": "2026-06-22",
                    "promo_type": "percent_off",
                },
            ),
            ScriptPlanner.tool_step(
                "cmd_create_sale",
                {
                    "items": [{"sku": "HOOD-GRY-M", "quantity": 1}],
                    "order_date": "2026-06-21",
                    "payment_method": "cash",
                    "customer_id": None,
                    "customer_name": None,
                    "order_discount_pct": 0,
                },
            ),
            ScriptPlanner.text_step(""),
        ]
    )
    orchestrator = Orchestrator(planner=planner, registry=tool_registry)
    result = orchestrator.run_turn(
        "Put hoodies on 20% off, then ring up one Gray Medium hoodie on 2026-06-21 and tell me the price.",
        session=session_context,
    )
    assert result.tool_calls_executed == (
        "cmd_create_promotion",
        "cmd_create_sale",
    )
    assert "$48.00" in result.response
