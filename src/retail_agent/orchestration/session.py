from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass
class SessionContext:
    """Working memory injected into the planner system prompt."""

    reference_date: date
    last_order_id: str | None = None
    last_return_id: str | None = None
    last_po_id: str | None = None
    last_promo_id: str | None = None

    def resolve_order_id(self, order_id: str | None) -> str | None:
        if order_id is None:
            return self.last_order_id
        normalized = order_id.strip().lower()
        if normalized in {"last", "that", "this"}:
            return self.last_order_id
        return order_id

    def resolve_po_id(self, po_id: str | None) -> str | None:
        if po_id is None:
            return self.last_po_id
        normalized = po_id.strip().lower()
        if normalized in {"last", "that", "this"}:
            return self.last_po_id
        return po_id

    def update_from_tool(self, tool_name: str, payload: dict[str, Any]) -> None:
        data = payload.get("data") if payload.get("ok") else None
        if not isinstance(data, dict):
            return
        if tool_name == "cmd_create_sale":
            self.last_order_id = data.get("order_id", self.last_order_id)
        elif tool_name == "cmd_create_return":
            self.last_return_id = data.get("return_id", self.last_return_id)
            self.last_order_id = data.get("order_id", self.last_order_id)
        elif tool_name in {"cmd_create_reorders", "cmd_receive_purchase_order"}:
            if tool_name == "cmd_create_reorders":
                orders = data.get("purchase_orders") or []
                if orders:
                    self.last_po_id = orders[0].get("po_id", self.last_po_id)
            else:
                self.last_po_id = data.get("po_id", self.last_po_id)
        elif tool_name == "cmd_create_promotion":
            self.last_promo_id = data.get("promo_id", self.last_promo_id)

    def to_prompt_block(self) -> str:
        lines = [f"Reference date (today): {self.reference_date.isoformat()}"]
        if self.last_order_id:
            lines.append(f"Last order ID: {self.last_order_id}")
        if self.last_return_id:
            lines.append(f"Last return ID: {self.last_return_id}")
        if self.last_po_id:
            lines.append(f"Last purchase order ID: {self.last_po_id}")
        if self.last_promo_id:
            lines.append(f"Last promotion ID: {self.last_promo_id}")
        return "\n".join(lines)


@dataclass
class ConversationState:
    messages: list[dict[str, Any]] = field(default_factory=list)

    def append_user(self, content: str) -> None:
        self.messages.append({"role": "user", "content": content})

    def append_assistant(self, content: str) -> None:
        self.messages.append({"role": "assistant", "content": content})

    def append_tool_result(self, call_id: str, payload: dict[str, Any]) -> None:
        self.messages.append(
            {
                "role": "tool",
                "tool_call_id": call_id,
                "content": _serialize(payload),
            }
        )

    def append_assistant_tool_calls(
        self,
        content: str | None,
        tool_calls: list[dict[str, Any]],
    ) -> None:
        self.messages.append(
            {
                "role": "assistant",
                "content": content,
                "tool_calls": tool_calls,
            }
        )


def _serialize(payload: dict[str, Any]) -> str:
    import json

    return json.dumps(payload, default=str)
