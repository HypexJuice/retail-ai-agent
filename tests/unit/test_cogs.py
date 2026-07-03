"""Rule 1 — Northwind COGS per product (DATA_DICTIONARY.md)."""

from __future__ import annotations

from decimal import Decimal

from retail_agent.domain.pricing import COGS_BY_PRODUCT


def test_cogs_map_matches_frozen_northwind_costs() -> None:
    assert COGS_BY_PRODUCT == {
        "P-TEE": Decimal("10.00"),
        "P-HOOD": Decimal("28.00"),
        "P-TOTE": Decimal("7.00"),
        "P-MUG": Decimal("5.00"),
        "P-SOCK": Decimal("3.00"),
    }
