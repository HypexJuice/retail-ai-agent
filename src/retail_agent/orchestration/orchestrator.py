from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from retail_agent.domain.exceptions import DomainError
from retail_agent.orchestration.grounding import (
    grounding_retry_message,
    turn_has_read_evidence,
    turn_requires_grounding,
)
from retail_agent.orchestration.planner import Planner, PlannerResponse, ToolCallRequest
from retail_agent.orchestration.session import ConversationState, SessionContext
from retail_agent.orchestration.synthesis import synthesize_read
from retail_agent.orchestration.verification import VerificationResult, verify_write
from retail_agent.tools.policy_gate import PolicyGate
from retail_agent.tools.registry import ToolRegistry

SYSTEM_PROMPT = """You are the AI operator for a small retail store.
Use the provided tools for every factual question about inventory, orders, pricing, and analytics.
Never invent totals, SKUs, or stock levels — call tools and narrate their results.

Read tool routing:
- Analytics, rankings, totals, spend, counts → query_report (or query_top_products_by_margin / query_stockout_risk when they fit exactly).
- Row listings (orders, returns, POs) → query_list.
- Resolve names to ids (customer, supplier, product/SKU) → query_resolve before writes or filtered queries.
- Relative dates (last month, last 30 days) → query_resolve_period, then pass dates to query_report or query_list.

Period cheat sheet at reference date 2026-06-19: last_month = 2026-05-01 to 2026-05-31.

When the user asks for multiple actions in one message (e.g. "create a promo, then ring up X and tell me the price"), complete every action before your final reply.
For product promotions use scope_ref product_id values such as P-HOOD (all hoodies) or P-TEE (Classic Tee).
Item promotions are applied via cmd_create_promotion only — never duplicate them with order_discount_pct on cmd_create_sale.
When the user says "refund that" or similar, use the last order ID from session context.
Today's date and session anchors are provided below."""

TOOL_CALL_ORDER: dict[str, int] = {
    "cmd_create_promotion": 0,
    "cmd_create_sale": 1,
    "cmd_create_return": 2,
    "cmd_create_reorders": 3,
    "cmd_receive_purchase_order": 4,
}

READ_SYNTHESIS_TOOLS = frozenset(
    {
        "query_report",
        "query_list",
        "query_resolve",
        "query_top_products_by_margin",
        "query_stockout_risk",
    }
)


def _order_tool_calls(calls: tuple[ToolCallRequest, ...]) -> list[ToolCallRequest]:
    """Run promotions before dependent sales when the planner batches writes."""
    return sorted(
        enumerate(calls),
        key=lambda item: (TOOL_CALL_ORDER.get(item[1].name, 100), item[0]),
    )


@dataclass(frozen=True, slots=True)
class TurnResult:
    response: str
    session: SessionContext
    tool_calls_executed: tuple[str, ...] = ()


@dataclass
class Orchestrator:
    planner: Planner
    registry: ToolRegistry
    policy_gate: PolicyGate | None = None
    max_tool_iterations: int = 8

    def __post_init__(self) -> None:
        if self.policy_gate is None:
            self.policy_gate = PolicyGate()

    def run_turn(
        self,
        user_message: str,
        *,
        session: SessionContext,
        conversation: ConversationState | None = None,
        trace_id: str | None = None,
        turn_id: str | None = None,
    ) -> TurnResult:
        trace_id = trace_id or str(uuid4())
        turn_id = turn_id or str(uuid4())
        state = conversation or ConversationState()
        state.append_user(user_message)

        system_prompt = self._build_system_prompt(session)
        tools = self.registry.list_openai_tools()
        executed: list[str] = []
        pending_response: str | None = None
        last_read_payload: dict[str, Any] | None = None
        last_read_tool: str | None = None

        for _ in range(self.max_tool_iterations):
            plan = self.planner.plan(
                system_prompt=system_prompt,
                messages=state.messages,
                tools=tools,
            )
            if not plan.tool_calls:
                text = plan.text or pending_response
                if text and turn_requires_grounding(user_message, text):
                    if not turn_has_read_evidence(
                        tool_calls_executed=tuple(executed),
                        messages=state.messages,
                    ):
                        state.append_user(grounding_retry_message())
                        continue
                if text is None and last_read_tool and last_read_payload:
                    text = synthesize_read(last_read_tool, last_read_payload)
                final = text or "I couldn't determine a response."
                state.append_assistant(final)
                return TurnResult(
                    response=final,
                    session=session,
                    tool_calls_executed=tuple(executed),
                )

            assistant_tool_calls = [
                {
                    "id": call.call_id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": call.arguments},
                }
                for call in plan.tool_calls
            ]
            state.append_assistant_tool_calls(plan.text, assistant_tool_calls)

            batch_ok = True

            for _, call in _order_tool_calls(plan.tool_calls):
                payload = self._execute_tool(call, session, trace_id, turn_id)
                executed.append(call.name)
                session.update_from_tool(call.name, payload)
                state.append_tool_result(call.call_id, payload)

                if not payload.get("ok"):
                    batch_ok = False
                    break

                if call.name in READ_SYNTHESIS_TOOLS:
                    last_read_tool = call.name
                    last_read_payload = payload

                if self.registry.is_write_tool(call.name):
                    verification = verify_write(
                        self.registry,
                        call.name,
                        payload,
                        session=session,
                        trace_id=trace_id,
                        turn_id=turn_id,
                    )
                    if not verification.ok:
                        state.append_user(self._verification_retry_message(verification))
                        batch_ok = False
                        break
                    if len(plan.tool_calls) == 1:
                        pending_response = self._synthesize_write(
                            call.name,
                            payload,
                            verification,
                        )

            if not batch_ok:
                continue

            if plan.text:
                state.append_assistant(plan.text)
                return TurnResult(
                    response=plan.text,
                    session=session,
                    tool_calls_executed=tuple(executed),
                )

            if (
                len(plan.tool_calls) == 1
                and last_read_tool
                and last_read_payload
                and last_read_tool in READ_SYNTHESIS_TOOLS
            ):
                synthesized = synthesize_read(last_read_tool, last_read_payload)
                if synthesized:
                    pending_response = synthesized

        return TurnResult(
            response=pending_response or "I hit the tool iteration limit for this turn.",
            session=session,
            tool_calls_executed=tuple(executed),
        )

    def _build_system_prompt(self, session: SessionContext) -> str:
        return f"{SYSTEM_PROMPT}\n\n{session.to_prompt_block()}"

    def _execute_tool(
        self,
        call: ToolCallRequest,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        gate = self.policy_gate
        assert gate is not None
        try:
            return self.registry.execute_raw(
                call.name,
                call.arguments,
                session=session,
                trace_id=trace_id,
                turn_id=turn_id,
            )
        except DomainError as exc:
            return gate.format_error(exc).to_tool_payload()
        except Exception as exc:
            return gate.format_error(exc).to_tool_payload()

    def _verification_retry_message(self, verification: VerificationResult) -> str:
        return (
            "Write verification failed: "
            f"{verification.message} Re-plan using tools; do not guess."
        )

    def _synthesize_write(
        self,
        tool_name: str,
        payload: dict[str, Any],
        verification: VerificationResult,
    ) -> str:
        data = payload["data"]
        if tool_name == "cmd_create_sale":
            lines = ", ".join(
                f"{line['quantity']}× {line['sku']} @ ${line['paid_unit_price']}"
                for line in data["lines"]
            )
            return (
                f"Sale {data['order_id']} recorded on {data['order_date']} "
                f"for ${data['total']} ({lines}). {verification.message}"
            )
        if tool_name == "cmd_create_return":
            restock = "restocked" if data["restocked"] else "not restocked"
            return (
                f"Return {data['return_id']} on order {data['order_id']}: "
                f"{data['quantity']}× {data['sku']} ({data['condition']}), "
                f"refund ${data['refund_amount']}, {restock}."
            )
        if tool_name == "cmd_create_reorders":
            orders = data["purchase_orders"]
            if not orders:
                return "Nothing was below its reorder point."
            parts = [
                f"PO {po['po_id']}: {po['qty_ordered']}× {po['product_name']} "
                f"from {po['supplier_id']} @ ${po['unit_cost']}"
                for po in orders
            ]
            return "Created purchase orders: " + "; ".join(parts) + "."
        if tool_name == "cmd_receive_purchase_order":
            return (
                f"Received {data['quantity_received']} units on {data['po_id']} "
                f"({data['qty_received_total']}/{data['qty_ordered']} total). "
                f"{data['sku']} on hand is now {data['on_hand_after']}. "
                f"{verification.message}"
            )
        if tool_name == "cmd_create_promotion":
            return (
                f"Promotion {data['promo_id']} created: {data['description']} "
                f"({data['value']}% off {data['scope_ref']}) "
                f"from {data['start_date']} to {data['end_date']}."
            )
        return verification.message
