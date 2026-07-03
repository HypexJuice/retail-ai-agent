from __future__ import annotations

from typing import Any


def synthesize_read(tool_name: str, payload: dict[str, Any]) -> str | None:
    if not payload.get("ok"):
        return None
    data = payload["data"]

    if tool_name == "query_report":
        rows = data.get("rows") or []
        if not rows:
            return "No rows matched that report."
        lines = [
            f"{row['rank']}. {row['label']} ({row['key']}): {row['value']}"
            for row in rows
        ]
        return "Report results:\n" + "\n".join(lines)

    if tool_name == "query_list":
        rows = data.get("rows") or []
        if not rows:
            return "No records matched that list query."
        return f"Found {len(rows)} record(s):\n" + "\n".join(str(row) for row in rows)

    if tool_name == "query_resolve":
        if data.get("ambiguous"):
            candidates = ", ".join(data.get("candidates") or [])
            return f"Ambiguous match; candidates: {candidates}"
        return f"Resolved {data['entity_type']} to {data.get('label') or data.get('id')}."

    if tool_name == "query_top_products_by_margin":
        products = data.get("products") or []
        if not products:
            return "No product margins in that period."
        lines = [
            f"{row['rank']}. {row['product_name']} ({row['product_id']}): margin ${row['margin']}"
            for row in products
        ]
        return "Top products by margin:\n" + "\n".join(lines)

    if tool_name == "query_stockout_risk":
        products = data.get("products") or []
        if not products:
            return "No products flagged for stock-out risk."
        lines = [
            f"{row['product_name']} ({row['product_id']}): on hand {row['total_on_hand']}, "
            f"days of cover {row['days_of_cover']}"
            for row in products
        ]
        return "Stock-out risk:\n" + "\n".join(lines)

    return None
