from __future__ import annotations

import re
from typing import Any

FACTUAL_PATTERNS = (
    re.compile(r"\$\s*\d"),
    re.compile(r"\b\d+(?:\.\d{2})?\b"),
    re.compile(
        r"\b(revenue|margin|total|spend|orders?|units|refund|cost|stock|quantity)\b",
        re.IGNORECASE,
    ),
)

READ_TOOLS = frozenset(
    {
        "query_report",
        "query_list",
        "query_resolve",
        "query_search_products",
        "query_get_customer",
        "query_get_order",
        "query_get_inventory",
        "query_top_products_by_margin",
        "query_stockout_risk",
    }
)


def turn_requires_grounding(user_message: str, assistant_text: str) -> bool:
    combined = f"{user_message}\n{assistant_text}"
    return any(pattern.search(combined) for pattern in FACTUAL_PATTERNS)


def turn_has_read_evidence(
    *,
    tool_calls_executed: tuple[str, ...],
    messages: list[dict[str, Any]],
) -> bool:
    if tool_calls_executed:
        return True
    for message in reversed(messages):
        if message.get("role") != "tool":
            continue
        content = message.get("content", "")
        if '"ok": true' in content.lower() or '"ok":true' in content.lower():
            return True
    return False


def grounding_retry_message() -> str:
    return (
        "Your reply included factual store numbers without calling a read tool. "
        "Use query_report for analytics, query_list for row listings, or the "
        "appropriate query_get_* tool, then answer from tool results only."
    )
