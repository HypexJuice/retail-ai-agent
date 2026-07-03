from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from retail_agent.tools.registry import ToolRegistry


@dataclass(frozen=True, slots=True)
class VerificationResult:
    ok: bool
    message: str


def verify_write(
    registry: ToolRegistry,
    tool_name: str,
    write_result: dict[str, Any],
    *,
    session,
    trace_id: str,
    turn_id: str,
) -> VerificationResult:
    if not write_result.get("ok"):
        return VerificationResult(ok=True, message="Skipped failed write.")

    data = write_result["data"]
    if tool_name == "cmd_create_sale":
        return _verify_sale(registry, data, session=session, trace_id=trace_id, turn_id=turn_id)
    if tool_name == "cmd_create_return":
        return _verify_return(registry, data, session=session, trace_id=trace_id, turn_id=turn_id)
    if tool_name == "cmd_receive_purchase_order":
        return _verify_receive_po(registry, data, session=session, trace_id=trace_id, turn_id=turn_id)
    if tool_name == "cmd_create_reorders":
        return _verify_reorders(data)
    if tool_name == "cmd_create_promotion":
        return VerificationResult(
            ok=True,
            message=(
                f"Promotion {data['promo_id']} active {data['start_date']} to {data['end_date']} "
                f"on {data['scope_ref']}."
            ),
        )
    return VerificationResult(ok=True, message="Write accepted.")


def _verify_sale(
    registry: ToolRegistry,
    data: dict[str, Any],
    *,
    session,
    trace_id: str,
    turn_id: str,
) -> VerificationResult:
    readback = registry.execute_raw(
        "query_get_order",
        {"order_id": data["order_id"]},
        session=session,
        trace_id=trace_id,
        turn_id=turn_id,
    )
    if not readback.get("ok"):
        return VerificationResult(ok=False, message="Order read-back failed.")
    expected_total = Decimal(data["total"])
    actual_total = Decimal(readback["data"]["total"])
    if expected_total != actual_total:
        return VerificationResult(
            ok=False,
            message=f"Order total mismatch: expected {expected_total}, read {actual_total}.",
        )
    for expected_line, actual_line in zip(
        data["lines"],
        readback["data"]["lines"],
        strict=True,
    ):
        if expected_line["sku"] != actual_line["sku"]:
            return VerificationResult(ok=False, message="Line SKU mismatch on read-back.")
        if Decimal(expected_line["line_total"]) != Decimal(actual_line["line_total"]):
            return VerificationResult(
                ok=False,
                message=f"Line total mismatch for {expected_line['sku']}.",
            )
    return VerificationResult(ok=True, message="Order read-back verified.")


def _verify_return(
    registry: ToolRegistry,
    data: dict[str, Any],
    *,
    session,
    trace_id: str,
    turn_id: str,
) -> VerificationResult:
    readback = registry.execute_raw(
        "query_list",
        {
            "entity": "returns",
            "order_id": data["order_id"],
            "limit": 20,
        },
        session=session,
        trace_id=trace_id,
        turn_id=turn_id,
    )
    if not readback.get("ok"):
        return VerificationResult(ok=False, message="Return list read-back failed.")
    rows = readback["data"]["rows"]
    match = next((row for row in rows if row["return_id"] == data["return_id"]), None)
    if match is None:
        return VerificationResult(ok=False, message="Return not found on read-back.")
    if Decimal(match["refund_amount"]) != Decimal(data["refund_amount"]):
        return VerificationResult(ok=False, message="Return refund mismatch on read-back.")
    if data["restocked"]:
        inventory = registry.execute_raw(
            "query_get_inventory",
            {"sku": data["sku"]},
            session=session,
            trace_id=trace_id,
            turn_id=turn_id,
        )
        if not inventory.get("ok"):
            return VerificationResult(ok=False, message="Inventory read-back failed after return.")
    return VerificationResult(
        ok=True,
        message=f"Return {data['return_id']} recorded with refund {data['refund_amount']}.",
    )


def _verify_receive_po(
    registry: ToolRegistry,
    data: dict[str, Any],
    *,
    session,
    trace_id: str,
    turn_id: str,
) -> VerificationResult:
    readback = registry.execute_raw(
        "query_get_inventory",
        {"sku": data["sku"]},
        session=session,
        trace_id=trace_id,
        turn_id=turn_id,
    )
    if not readback.get("ok"):
        return VerificationResult(ok=False, message="Inventory read-back failed.")
    actual = readback["data"]["on_hand_qty"]
    expected = data["on_hand_after"]
    if actual != expected:
        return VerificationResult(
            ok=False,
            message=f"Inventory mismatch for {data['sku']}: expected {expected}, got {actual}.",
        )
    return VerificationResult(ok=True, message="Inventory read-back verified.")


def _verify_reorders(data: dict[str, Any]) -> VerificationResult:
    orders = data.get("purchase_orders") or []
    if not orders:
        return VerificationResult(ok=True, message="No reorders were required.")
    po = orders[0]
    return VerificationResult(
        ok=True,
        message=f"Purchase order {po['po_id']} created for {po['product_name']}.",
    )
