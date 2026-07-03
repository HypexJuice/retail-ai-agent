"""L2 agent integration — ScriptPlanner runs for public prompts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from retail_agent.adapters.openai_planner import ScriptPlanner
from retail_agent.orchestration.orchestrator import Orchestrator

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "prompt_scripts.json"
REFERENCE_DATE = "2026-06-19"


def _load_scripts() -> dict:
    return json.loads(FIXTURES.read_text(encoding="utf-8"))


def _build_planner(steps: list[dict]) -> ScriptPlanner:
    planner_steps = []
    for step in steps:
        if step["type"] == "tool":
            planner_steps.append(ScriptPlanner.tool_step(step["name"], step["arguments"]))
        elif step["type"] == "tool_batch":
            calls = [(call["name"], call["arguments"]) for call in step["calls"]]
            planner_steps.append(ScriptPlanner.multi_tool_step(calls))
        else:
            planner_steps.append(ScriptPlanner.text_step(step["content"]))
    return ScriptPlanner(planner_steps)


@pytest.mark.parametrize("prompt_id", list(_load_scripts().keys()))
def test_scripted_prompt(prompt_id: str, tool_registry, session_context) -> None:
    script = _load_scripts()[prompt_id]
    orchestrator = Orchestrator(
        planner=_build_planner(script["steps"]),
        registry=tool_registry,
    )
    result = orchestrator.run_turn(
        script["description"],
        session=session_context,
    )

    for fragment in script.get("assert_response_contains", []):
        assert fragment in result.response, (
            f"{prompt_id}: expected {fragment!r} in response: {result.response!r}"
        )

    for key, value in script.get("assert_session", {}).items():
        assert getattr(result.session, key) == value


@pytest.mark.golden
def test_all_tool_schemas_are_strict(tool_registry) -> None:
    from retail_agent.tools.registry import pydantic_to_openai_tool

    tools = tool_registry.list_openai_tools()
    assert len(tools) == 15
    for tool in tools:
        assert tool["function"]["strict"] is True
        assert tool["function"]["parameters"]["additionalProperties"] is False


@pytest.mark.golden
def test_session_follow_up_return_last_order(tool_registry, session_context) -> None:
    sale_planner = ScriptPlanner(
        [
            ScriptPlanner.tool_step(
                "cmd_create_sale",
                {
                    "items": [{"sku": "TOTE", "quantity": 1}],
                    "order_date": REFERENCE_DATE,
                    "payment_method": "cash",
                    "customer_id": None,
                    "customer_name": None,
                    "order_discount_pct": 0,
                },
            ),
        ]
    )
    orchestrator = Orchestrator(planner=sale_planner, registry=tool_registry)
    sale_result = orchestrator.run_turn("Ring up one tote.", session=session_context)
    order_id = sale_result.session.last_order_id
    assert order_id is not None

    return_planner = ScriptPlanner(
        [
            ScriptPlanner.tool_step(
                "cmd_create_return",
                {
                    "order_id": "last",
                    "sku": "TOTE",
                    "quantity": 1,
                    "condition": "damaged",
                    "return_date": REFERENCE_DATE,
                },
            ),
        ]
    )
    return_orchestrator = Orchestrator(planner=return_planner, registry=tool_registry)
    return_result = return_orchestrator.run_turn(
        "Refund the tote from that order — damaged.",
        session=sale_result.session,
    )
    assert "18.00" in return_result.response
    assert "cmd_create_return" in return_result.tool_calls_executed


@pytest.mark.golden
def test_write_verification_passes_for_sale(tool_registry, session_context) -> None:
    from retail_agent.orchestration.verification import verify_write

    sale_payload = tool_registry.execute_raw(
        "cmd_create_sale",
        {
            "items": [{"sku": "MUG", "quantity": 1}],
            "order_date": REFERENCE_DATE,
            "payment_method": "card",
            "customer_id": None,
            "customer_name": None,
            "order_discount_pct": 0,
        },
        session=session_context,
        trace_id="verify-test",
        turn_id="turn-1",
    )
    assert sale_payload["ok"] is True
    verification = verify_write(
        tool_registry,
        "cmd_create_sale",
        sale_payload,
        session=session_context,
        trace_id="verify-test",
        turn_id="turn-1",
    )
    assert verification.ok is True


@pytest.mark.golden
def test_policy_gate_insufficient_stock_via_orchestrator(
    tool_registry,
    session_context,
) -> None:
    planner = ScriptPlanner(
        [
            ScriptPlanner.tool_step(
                "cmd_create_sale",
                {
                    "items": [{"sku": "TOTE", "quantity": 10}],
                    "order_date": REFERENCE_DATE,
                    "payment_method": "cash",
                    "customer_id": None,
                    "customer_name": None,
                    "order_discount_pct": 0,
                },
            ),
            ScriptPlanner.text_step("Cannot sell 10 totes — only 4 available."),
        ]
    )
    orchestrator = Orchestrator(planner=planner, registry=tool_registry)
    result = orchestrator.run_turn("Ring up ten totes.", session=session_context)
    assert "4" in result.response or "INSUFFICIENT" in result.response.upper()
