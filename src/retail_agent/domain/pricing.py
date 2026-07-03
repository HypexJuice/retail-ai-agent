from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

COGS_BY_PRODUCT: dict[str, Decimal] = {
    "P-TEE": Decimal("10.00"),
    "P-HOOD": Decimal("28.00"),
    "P-TOTE": Decimal("7.00"),
    "P-MUG": Decimal("5.00"),
    "P-SOCK": Decimal("3.00"),
}


class PromotionType(str, Enum):
    PERCENT_OFF = "percent_off"


class PromotionScopeType(str, Enum):
    PRODUCT = "product"
    CATEGORY = "category"


@dataclass(frozen=True, slots=True)
class Promotion:
    promo_id: str
    type: PromotionType
    value: Decimal
    scope_type: PromotionScopeType
    scope_ref: str
    start_date: date
    end_date: date


@dataclass(frozen=True, slots=True)
class ProductRef:
    product_id: str
    category: str
    retail_price: Decimal


def round_half_up(value: Decimal, places: int = 2) -> Decimal:
    quantizer = Decimal(10) ** -places
    return value.quantize(quantizer, rounding=ROUND_HALF_UP)


def apply_order_discount(unit_price: Decimal, order_discount_pct: int | Decimal) -> Decimal:
    """Per-unit price paid after order-level discount (rule 2)."""
    discount_pct = Decimal(order_discount_pct)
    multiplier = Decimal("1") - discount_pct / Decimal("100")
    return round_half_up(unit_price * multiplier)


def paid_unit_price(unit_price: Decimal, order_discount_pct: int | Decimal) -> Decimal:
    return apply_order_discount(unit_price, order_discount_pct)


def _promotion_applies(
    promotion: Promotion,
    product: ProductRef,
    sale_date: date,
) -> bool:
    if sale_date < promotion.start_date or sale_date > promotion.end_date:
        return False
    if promotion.scope_type == PromotionScopeType.PRODUCT:
        return promotion.scope_ref == product.product_id
    return promotion.scope_ref == product.category


def _percent_off_price(retail_price: Decimal, percent: Decimal) -> Decimal:
    multiplier = Decimal("1") - percent / Decimal("100")
    return round_half_up(retail_price * multiplier)


def resolve_promotional_unit_price(
    product: ProductRef,
    sale_date: date,
    promotions: Sequence[Promotion],
) -> Decimal:
    """Lowest pre-order-discount unit price from active promos (rule 5)."""
    candidates = [product.retail_price]
    for promotion in promotions:
        if not _promotion_applies(promotion, product, sale_date):
            continue
        if promotion.type == PromotionType.PERCENT_OFF:
            candidates.append(_percent_off_price(product.retail_price, promotion.value))
    return min(candidates)


def refund_amount(
    unit_price: Decimal,
    order_discount_pct: int | Decimal,
    quantity: int,
) -> Decimal:
    """Total refund for returned units at the price actually paid (rule 3)."""
    if quantity <= 0:
        return Decimal("0.00")
    paid = paid_unit_price(unit_price, order_discount_pct)
    return round_half_up(paid * quantity)


def max_refund_for_line(
    unit_price: Decimal,
    order_discount_pct: int | Decimal,
    sold_quantity: int,
) -> Decimal:
    """Maximum refund allowed for a line — full amount paid on that line."""
    return refund_amount(unit_price, order_discount_pct, sold_quantity)
