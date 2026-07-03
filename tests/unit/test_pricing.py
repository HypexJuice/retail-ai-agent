from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from retail_agent.domain.policies import (
    SupplierOffer,
    assert_return_allowed,
    select_supplier,
)
from retail_agent.domain.pricing import (
    ProductRef,
    Promotion,
    PromotionScopeType,
    PromotionType,
    apply_order_discount,
    max_refund_for_line,
    paid_unit_price,
    refund_amount,
    resolve_promotional_unit_price,
    round_half_up,
)
from retail_agent.domain.exceptions import ReturnQtyExceededError

HOODIE = ProductRef(
    product_id="P-HOOD",
    category="apparel",
    retail_price=Decimal("60.00"),
)
TOTE = ProductRef(
    product_id="P-TOTE",
    category="goods",
    retail_price=Decimal("18.00"),
)
CLASSIC_TEE = ProductRef(
    product_id="P-TEE",
    category="apparel",
    retail_price=Decimal("25.00"),
)


class TestOrderO1006:
    """Order O-1006: 10% order discount on hoodie and tote lines."""

    ORDER_DISCOUNT_PCT = 10
    HOODIE_UNIT_PRICE = Decimal("60.00")
    TOTE_UNIT_PRICE = Decimal("18.00")

    def test_hoodie_paid_unit_price(self) -> None:
        assert paid_unit_price(self.HOODIE_UNIT_PRICE, self.ORDER_DISCOUNT_PCT) == Decimal(
            "54.00"
        )

    def test_tote_paid_unit_price(self) -> None:
        assert paid_unit_price(self.TOTE_UNIT_PRICE, self.ORDER_DISCOUNT_PCT) == Decimal(
            "16.20"
        )

    def test_hoodie_return_matches_seed_refund(self) -> None:
        refund = refund_amount(
            self.HOODIE_UNIT_PRICE,
            self.ORDER_DISCOUNT_PCT,
            quantity=1,
        )
        assert refund == Decimal("54.00")

    def test_tote_damaged_return_matches_seed_refund(self) -> None:
        refund = refund_amount(
            self.TOTE_UNIT_PRICE,
            self.ORDER_DISCOUNT_PCT,
            quantity=1,
        )
        assert refund == Decimal("16.20")


class TestRefunds:
    def test_refund_never_exceeds_amount_paid_on_line(self) -> None:
        unit_price = Decimal("60.00")
        order_discount_pct = 10
        sold_quantity = 2

        max_refund = max_refund_for_line(unit_price, order_discount_pct, sold_quantity)
        partial_refund = refund_amount(unit_price, order_discount_pct, quantity=1)

        assert partial_refund <= max_refund
        assert refund_amount(unit_price, order_discount_pct, quantity=2) == max_refund

    def test_return_policy_blocks_over_refund_quantity(self) -> None:
        with pytest.raises(ReturnQtyExceededError) as exc_info:
            assert_return_allowed(
                sku="HOOD-NVY-L",
                return_quantity=2,
                sold_quantity=2,
                prior_return_quantity=1,
            )
        assert exc_info.value.code == "RETURN_QTY_EXCEEDED"
        assert exc_info.value.returnable == 1


class TestPromotionResolution:
    def test_spring_tee_sale_may_pricing(self) -> None:
        promo = Promotion(
            promo_id="PR-001",
            type=PromotionType.PERCENT_OFF,
            value=Decimal("20"),
            scope_type=PromotionScopeType.PRODUCT,
            scope_ref="P-TEE",
            start_date=date(2026, 5, 1),
            end_date=date(2026, 5, 7),
        )
        price = resolve_promotional_unit_price(
            CLASSIC_TEE,
            sale_date=date(2026, 5, 2),
            promotions=[promo],
        )
        assert price == Decimal("20.00")

    def test_hoodie_promo_for_prompt_8(self) -> None:
        promo = Promotion(
            promo_id="PR-TEST",
            type=PromotionType.PERCENT_OFF,
            value=Decimal("20"),
            scope_type=PromotionScopeType.PRODUCT,
            scope_ref="P-HOOD",
            start_date=date(2026, 6, 20),
            end_date=date(2026, 6, 22),
        )
        price = resolve_promotional_unit_price(
            HOODIE,
            sale_date=date(2026, 6, 21),
            promotions=[promo],
        )
        assert price == Decimal("48.00")

    def test_order_discount_stacks_on_top_of_promo_unit_price(self) -> None:
        """Document double-discount failure mode: promo + order_discount_pct both apply."""
        promo = Promotion(
            promo_id="PR-TEST",
            type=PromotionType.PERCENT_OFF,
            value=Decimal("20"),
            scope_type=PromotionScopeType.PRODUCT,
            scope_ref="P-HOOD",
            start_date=date(2026, 6, 20),
            end_date=date(2026, 6, 22),
        )
        unit_price = resolve_promotional_unit_price(
            HOODIE,
            sale_date=date(2026, 6, 21),
            promotions=[promo],
        )
        assert unit_price == Decimal("48.00")
        assert paid_unit_price(unit_price, 20) == Decimal("38.40")

    def test_promo_outside_window_uses_list_price(self) -> None:
        promo = Promotion(
            promo_id="PR-FUTURE",
            type=PromotionType.PERCENT_OFF,
            value=Decimal("20"),
            scope_type=PromotionScopeType.PRODUCT,
            scope_ref="P-HOOD",
            start_date=date(2026, 6, 20),
            end_date=date(2026, 6, 22),
        )
        before_window = resolve_promotional_unit_price(
            HOODIE,
            sale_date=date(2026, 6, 19),
            promotions=[promo],
        )
        assert before_window == Decimal("60.00")

    def test_category_promo_applies_to_apparel(self) -> None:
        promo = Promotion(
            promo_id="PR-APPAREL",
            type=PromotionType.PERCENT_OFF,
            value=Decimal("20"),
            scope_type=PromotionScopeType.CATEGORY,
            scope_ref="apparel",
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 30),
        )
        price = resolve_promotional_unit_price(
            HOODIE,
            sale_date=date(2026, 6, 15),
            promotions=[promo],
        )
        assert price == Decimal("48.00")

    def test_lowest_price_wins_when_multiple_promos_apply(self) -> None:
        weaker = Promotion(
            promo_id="PR-WEAK",
            type=PromotionType.PERCENT_OFF,
            value=Decimal("10"),
            scope_type=PromotionScopeType.CATEGORY,
            scope_ref="apparel",
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 30),
        )
        stronger = Promotion(
            promo_id="PR-STRONG",
            type=PromotionType.PERCENT_OFF,
            value=Decimal("20"),
            scope_type=PromotionScopeType.PRODUCT,
            scope_ref="P-HOOD",
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 30),
        )
        price = resolve_promotional_unit_price(
            HOODIE,
            sale_date=date(2026, 6, 15),
            promotions=[weaker, stronger],
        )
        assert price == Decimal("48.00")


class TestSupplierPolicy:
    def test_no_eligible_supplier_raises(self) -> None:
        from retail_agent.domain.exceptions import SupplierIneligibleError

        offers = [SupplierOffer("SUP-PG", "P-TOTE", Decimal("6.50"), 14)]
        with pytest.raises(SupplierIneligibleError) as exc_info:
            select_supplier(offers)
        assert exc_info.value.product_id == "P-TOTE"

    def test_tote_reorder_selects_northwind_not_pioneer(self) -> None:
        offers = [
            SupplierOffer("SUP-NW", "P-TOTE", Decimal("7.00"), 7),
            SupplierOffer("SUP-PG", "P-TOTE", Decimal("6.50"), 14),
        ]
        selected = select_supplier(offers)
        assert selected.supplier_id == "SUP-NW"


class TestRoundingProperties:
    @given(
        unit_price=st.decimals(
            min_value=Decimal("0.01"),
            max_value=Decimal("999.99"),
            places=2,
        ),
        discount_pct=st.integers(min_value=0, max_value=100),
    )
    def test_order_discount_is_half_up_to_cents(
        self,
        unit_price: Decimal,
        discount_pct: int,
    ) -> None:
        paid = apply_order_discount(unit_price, discount_pct)
        assert paid == round_half_up(paid)
        assert paid.as_tuple().exponent == -2

    @given(
        unit_price=st.decimals(
            min_value=Decimal("0.01"),
            max_value=Decimal("999.99"),
            places=2,
        ),
        discount_pct=st.integers(min_value=0, max_value=100),
        quantity=st.integers(min_value=1, max_value=20),
    )
    def test_refund_never_exceeds_line_total(
        self,
        unit_price: Decimal,
        discount_pct: int,
        quantity: int,
    ) -> None:
        line_total = refund_amount(unit_price, discount_pct, quantity)
        paid = paid_unit_price(unit_price, discount_pct)
        assert line_total <= round_half_up(paid * quantity)
        assert line_total == round_half_up(paid * quantity)
