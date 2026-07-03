"""Pure domain kernel — no DB, HTTP, or LLM imports."""

from retail_agent.domain.exceptions import (
    AmbiguityError,
    DomainError,
    InsufficientStockError,
    ProductNotFoundError,
    ReturnQtyExceededError,
    SupplierIneligibleError,
)
from retail_agent.domain.policies import (
    MAX_LEAD_TIME_DAYS,
    SupplierOffer,
    assert_return_allowed,
    assert_sufficient_stock,
    assert_unambiguous_match,
    returnable_quantity,
    select_supplier,
)
from retail_agent.domain.pricing import (
    COGS_BY_PRODUCT,
    ProductRef,
    Promotion,
    PromotionScopeType,
    PromotionType,
    apply_order_discount,
    paid_unit_price,
    refund_amount,
    resolve_promotional_unit_price,
    round_half_up,
)

__all__ = [
    "COGS_BY_PRODUCT",
    "MAX_LEAD_TIME_DAYS",
    "AmbiguityError",
    "DomainError",
    "InsufficientStockError",
    "ProductNotFoundError",
    "ProductRef",
    "Promotion",
    "PromotionScopeType",
    "PromotionType",
    "ReturnQtyExceededError",
    "SupplierIneligibleError",
    "SupplierOffer",
    "apply_order_discount",
    "assert_return_allowed",
    "assert_sufficient_stock",
    "assert_unambiguous_match",
    "paid_unit_price",
    "refund_amount",
    "resolve_promotional_unit_price",
    "returnable_quantity",
    "round_half_up",
    "select_supplier",
]
