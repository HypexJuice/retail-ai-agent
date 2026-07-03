from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class SaleLineSnapshot:
    sku: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


@dataclass(frozen=True, slots=True)
class SaleCreated:
    order_id: str
    order_date: date
    customer_id: str | None
    payment_method: str
    order_discount_pct: int
    lines: tuple[SaleLineSnapshot, ...]
    total: Decimal


@dataclass(frozen=True, slots=True)
class ReturnProcessed:
    return_id: str
    order_id: str
    sku: str
    quantity: int
    condition: str
    refund_amount: Decimal
    restocked: bool


@dataclass(frozen=True, slots=True)
class PurchaseOrderCreated:
    po_id: str
    supplier_id: str
    product_id: str
    qty_ordered: int
    unit_cost: Decimal
    order_date: date


@dataclass(frozen=True, slots=True)
class PurchaseOrderReceived:
    po_id: str
    product_id: str
    quantity_received: int
    qty_received_total: int
    qty_ordered: int
    status: str
    receive_date: date


@dataclass(frozen=True, slots=True)
class PromotionCreated:
    promo_id: str
    description: str
    scope_type: str
    scope_ref: str
    value: Decimal
    start_date: date
    end_date: date
