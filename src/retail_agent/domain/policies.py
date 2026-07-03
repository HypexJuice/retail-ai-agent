from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from retail_agent.domain.exceptions import (
    AmbiguityError,
    InsufficientStockError,
    ProductNotFoundError,
    ReturnQtyExceededError,
    SupplierIneligibleError,
)

MAX_LEAD_TIME_DAYS = 10


@dataclass(frozen=True, slots=True)
class SupplierOffer:
    supplier_id: str
    product_id: str
    unit_cost: Decimal
    lead_time_days: int


def select_supplier(offers: Sequence[SupplierOffer]) -> SupplierOffer:
    """Lowest unit_cost among suppliers with lead_time_days <= 10 (rule 4)."""
    eligible = [
        offer
        for offer in offers
        if offer.lead_time_days <= MAX_LEAD_TIME_DAYS
    ]
    if not eligible:
        product_id = offers[0].product_id if offers else "unknown"
        raise SupplierIneligibleError(product_id, MAX_LEAD_TIME_DAYS)
    return min(eligible, key=lambda offer: (offer.unit_cost, offer.supplier_id))


def assert_sufficient_stock(sku: str, requested: int, on_hand: int) -> None:
    if requested > on_hand:
        raise InsufficientStockError(sku, requested, on_hand)


def returnable_quantity(sold_quantity: int, prior_return_quantity: int) -> int:
    return sold_quantity - prior_return_quantity


def assert_return_allowed(
    sku: str,
    return_quantity: int,
    sold_quantity: int,
    prior_return_quantity: int = 0,
) -> None:
    returnable = returnable_quantity(sold_quantity, prior_return_quantity)
    if return_quantity > returnable:
        raise ReturnQtyExceededError(sku, return_quantity, returnable)


def assert_unambiguous_match(candidates: Sequence[str], *, query: str = "") -> str:
    if not candidates:
        raise ProductNotFoundError(query)
    if len(candidates) > 1:
        raise AmbiguityError(list(candidates))
    return candidates[0]
