"""Rules 6–7 — margin components, revenue kept, stock-out analytics."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from retail_agent.domain.analytics import (
    OrderLineFact,
    ProductVelocityFact,
    ReturnFact,
    VariantInventoryFact,
    assess_stockout_risk,
    compute_days_of_cover,
    compute_product_margins,
    line_revenue,
)


MAY_START = date(2026, 5, 1)
MAY_END = date(2026, 5, 31)


class TestMarginComponents:
    def test_good_return_reduces_revenue_and_cogs(self) -> None:
        lines = [
            OrderLineFact(
                sku="HOOD-NVY-L",
                product_id="P-HOOD",
                product_name="Hoodie",
                quantity=2,
                unit_price=Decimal("60.00"),
                order_discount_pct=10,
                order_date=date(2026, 5, 10),
            )
        ]
        returns = [
            ReturnFact(
                sku="HOOD-NVY-L",
                product_id="P-HOOD",
                quantity=1,
                condition="good",
                refund_amount=Decimal("54.00"),
                return_date=date(2026, 5, 16),
            )
        ]
        margins = compute_product_margins(
            lines,
            returns,
            period_start=MAY_START,
            period_end=MAY_END,
        )
        hood = next(row for row in margins if row.product_id == "P-HOOD")
        assert hood.revenue == Decimal("54.00")
        assert hood.cogs == Decimal("28.00")
        assert hood.margin == Decimal("26.00")

    def test_damaged_return_reduces_revenue_only(self) -> None:
        lines = [
            OrderLineFact(
                sku="TOTE",
                product_id="P-TOTE",
                product_name="Canvas Tote",
                quantity=1,
                unit_price=Decimal("18.00"),
                order_discount_pct=10,
                order_date=date(2026, 5, 10),
            )
        ]
        returns = [
            ReturnFact(
                sku="TOTE",
                product_id="P-TOTE",
                quantity=1,
                condition="damaged",
                refund_amount=Decimal("16.20"),
                return_date=date(2026, 5, 20),
            )
        ]
        margins = compute_product_margins(
            lines,
            returns,
            period_start=MAY_START,
            period_end=MAY_END,
        )
        tote = next(row for row in margins if row.product_id == "P-TOTE")
        assert tote.revenue == Decimal("0.00")
        assert tote.cogs == Decimal("7.00")
        assert tote.margin == Decimal("-7.00")

    def test_may_gross_revenue_and_revenue_kept(self) -> None:
        """Seed May orders minus May refund R-2001 ($54.00)."""
        lines = [
            OrderLineFact("TEE-BLU-M", "P-TEE", "Classic Tee", 2, Decimal("20.00"), 0, date(2026, 5, 2)),
            OrderLineFact("TOTE", "P-TOTE", "Canvas Tote", 1, Decimal("18.00"), 0, date(2026, 5, 3)),
            OrderLineFact("MUG", "P-MUG", "Mug", 1, Decimal("12.00"), 0, date(2026, 5, 3)),
            OrderLineFact("TEE-BLK-L", "P-TEE", "Classic Tee", 4, Decimal("20.00"), 0, date(2026, 5, 5)),
            OrderLineFact("HOOD-GRY-M", "P-HOOD", "Hoodie", 1, Decimal("60.00"), 0, date(2026, 5, 6)),
            OrderLineFact("TEE-BLU-S", "P-TEE", "Classic Tee", 4, Decimal("25.00"), 0, date(2026, 5, 8)),
            OrderLineFact("HOOD-NVY-L", "P-HOOD", "Hoodie", 2, Decimal("60.00"), 10, date(2026, 5, 10)),
            OrderLineFact("TOTE", "P-TOTE", "Canvas Tote", 1, Decimal("18.00"), 10, date(2026, 5, 10)),
            OrderLineFact("SOCK", "P-SOCK", "Socks", 10, Decimal("9.00"), 0, date(2026, 5, 12)),
            OrderLineFact("TEE-BLU-M", "P-TEE", "Classic Tee", 3, Decimal("25.00"), 0, date(2026, 5, 14)),
            OrderLineFact("TEE-BLK-M", "P-TEE", "Classic Tee", 3, Decimal("25.00"), 0, date(2026, 5, 14)),
            OrderLineFact("MUG", "P-MUG", "Mug", 3, Decimal("12.00"), 0, date(2026, 5, 15)),
            OrderLineFact("HOOD-GRY-L", "P-HOOD", "Hoodie", 2, Decimal("60.00"), 0, date(2026, 5, 18)),
            OrderLineFact("TEE-BLK-S", "P-TEE", "Classic Tee", 6, Decimal("25.00"), 0, date(2026, 5, 20)),
            OrderLineFact("TEE-BLU-L", "P-TEE", "Classic Tee", 6, Decimal("25.00"), 0, date(2026, 5, 20)),
            OrderLineFact("HOOD-GRY-M", "P-HOOD", "Hoodie", 2, Decimal("60.00"), 0, date(2026, 5, 22)),
            OrderLineFact("HOOD-NVY-M", "P-HOOD", "Hoodie", 2, Decimal("60.00"), 0, date(2026, 5, 22)),
            OrderLineFact("HOOD-GRY-L", "P-HOOD", "Hoodie", 1, Decimal("60.00"), 0, date(2026, 5, 22)),
            OrderLineFact("TOTE", "P-TOTE", "Canvas Tote", 8, Decimal("18.00"), 0, date(2026, 5, 25)),
            OrderLineFact("MUG", "P-MUG", "Mug", 6, Decimal("12.00"), 0, date(2026, 5, 28)),
            OrderLineFact("SOCK", "P-SOCK", "Socks", 10, Decimal("9.00"), 0, date(2026, 5, 29)),
            OrderLineFact("TEE-BLK-M", "P-TEE", "Classic Tee", 2, Decimal("25.00"), 0, date(2026, 5, 29)),
        ]
        gross = sum(line_revenue(line) for line in lines)
        returns = [
            ReturnFact(
                sku="HOOD-NVY-L",
                product_id="P-HOOD",
                quantity=1,
                condition="good",
                refund_amount=Decimal("54.00"),
                return_date=date(2026, 5, 16),
            )
        ]
        refunds = sum(
            ret.refund_amount
            for ret in returns
            if MAY_START <= ret.return_date <= MAY_END
        )
        revenue_kept = gross - refunds
        assert gross == Decimal("1786.20")
        assert revenue_kept == Decimal("1732.20")


class TestStockoutAnalytics:
    def test_zero_velocity_yields_none_days_of_cover(self) -> None:
        assert compute_days_of_cover(10, 0) is None

    def test_below_reorder_point_only_still_flagged(self) -> None:
        inventory = [
            VariantInventoryFact("MUG", "P-MUG", "Mug", 11, 12),
        ]
        velocity = [ProductVelocityFact("P-MUG", "Mug", 0)]
        risks = assess_stockout_risk(inventory, velocity, min_days_of_cover=14)
        assert len(risks) == 1
        mug = risks[0]
        assert mug.product_id == "P-MUG"
        assert mug.below_reorder_point is True
        assert mug.days_of_cover is None
        assert mug.flagged is True

    def test_low_days_of_cover_flags_without_reorder_breach(self) -> None:
        inventory = [
            VariantInventoryFact("TOTE", "P-TOTE", "Canvas Tote", 4, 10),
        ]
        velocity = [ProductVelocityFact("P-TOTE", "Canvas Tote", 10)]
        risks = assess_stockout_risk(inventory, velocity, min_days_of_cover=14)
        assert len(risks) == 1
        tote = risks[0]
        assert tote.days_of_cover == Decimal("12.00")
        assert tote.low_days_of_cover is True
