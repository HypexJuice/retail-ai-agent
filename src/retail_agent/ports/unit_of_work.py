from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from retail_agent.domain.analytics import (
    OrderLineFact,
    ProductVelocityFact,
    PurchaseOrderFact,
    ReturnFact,
)
from retail_agent.domain.events import (
    PromotionCreated,
    PurchaseOrderCreated,
    PurchaseOrderReceived,
    ReturnProcessed,
    SaleCreated,
)
from retail_agent.domain.pricing import ProductRef, Promotion


@dataclass(frozen=True, slots=True)
class ProductVariantInfo:
    sku: str
    product_id: str
    product_name: str
    category: str
    color: str | None
    size: str | None
    retail_price: Decimal


@dataclass(frozen=True, slots=True)
class OrderHeader:
    order_id: str
    order_date: date
    customer_id: str | None
    order_discount_pct: int
    payment_method: str


@dataclass(frozen=True, slots=True)
class OrderLineRecord:
    order_id: str
    line_no: int
    sku: str
    product_id: str
    product_name: str
    quantity: int
    unit_price: Decimal
    order_date: date
    order_discount_pct: int


@dataclass(frozen=True, slots=True)
class InventorySnapshot:
    sku: str
    product_id: str
    product_name: str
    on_hand_qty: int
    reorder_point: int
    reorder_qty: int


@dataclass(frozen=True, slots=True)
class PurchaseOrderRecord:
    po_id: str
    supplier_id: str
    product_id: str
    qty_ordered: int
    qty_received: int
    status: str
    order_date: date


@dataclass(frozen=True, slots=True)
class ReturnRecord:
    return_id: str
    return_date: date
    order_id: str
    sku: str
    product_id: str
    product_name: str
    quantity: int
    condition: str
    refund_amount: Decimal
    customer_id: str | None


@dataclass(frozen=True, slots=True)
class OrderSummary:
    order_id: str
    order_date: date
    customer_id: str | None
    customer_name: str | None
    payment_method: str
    total: Decimal


@dataclass(frozen=True, slots=True)
class OrderLineSummary:
    order_id: str
    order_date: date
    sku: str
    product_id: str
    product_name: str
    quantity: int
    line_total: Decimal
    customer_id: str | None


@dataclass(frozen=True, slots=True)
class PurchaseOrderSummary:
    po_id: str
    supplier_id: str
    supplier_name: str
    product_id: str
    product_name: str
    qty_ordered: int
    qty_received: int
    status: str
    order_date: date


@dataclass(frozen=True, slots=True)
class SupplierCatalogRecord:
    supplier_id: str
    product_id: str
    unit_cost: Decimal
    lead_time_days: int


class ProductRepository(Protocol):
    def get_product_ref(self, sku: str) -> ProductRef | None: ...

    def get_variant(self, sku: str) -> ProductVariantInfo | None: ...

    def search_variants(
        self,
        *,
        product_name: str | None = None,
        color: str | None = None,
        size: str | None = None,
    ) -> list[ProductVariantInfo]: ...

    def list_skus_for_product(self, product_id: str) -> list[str]: ...


class CustomerRepository(Protocol):
    def find_by_name(self, name: str) -> str | None: ...

    def get_name(self, customer_id: str) -> str | None: ...


class PromotionRepository(Protocol):
    def list_for_date(self, sale_date: date) -> list[Promotion]: ...

    def create(
        self,
        *,
        promo_id: str,
        description: str,
        promo_type: str,
        value: Decimal,
        scope_type: str,
        scope_ref: str,
        start_date: date,
        end_date: date,
    ) -> None: ...

    def next_promo_id(self) -> str: ...


class InventoryRepository(Protocol):
    def lock_and_get(self, sku: str) -> int: ...

    def get_on_hand(self, sku: str) -> int: ...

    def decrement(self, sku: str, quantity: int) -> None: ...

    def increment(self, sku: str, quantity: int) -> None: ...

    def list_all(self) -> list[InventorySnapshot]: ...

    def list_below_reorder_point(self) -> list[InventorySnapshot]: ...


class OrderRepository(Protocol):
    def next_order_id(self) -> str: ...

    def get_order(self, order_id: str) -> OrderHeader | None: ...

    def get_line(self, order_id: str, sku: str) -> OrderLineRecord | None: ...

    def list_lines(self, order_id: str) -> list[OrderLineRecord]: ...

    def create(
        self,
        *,
        order_id: str,
        order_date: date,
        customer_id: str | None,
        order_discount_pct: int,
        payment_method: str,
        lines: list[tuple[str, int, Decimal]],
    ) -> None: ...

    def list_lines_in_period(self, start: date, end: date) -> list[OrderLineFact]: ...

    def list_order_summaries(
        self,
        *,
        start: date | None = None,
        end: date | None = None,
        customer_id: str | None = None,
        order_id: str | None = None,
        limit: int = 20,
    ) -> list[OrderSummary]: ...

    def list_line_summaries(
        self,
        *,
        start: date | None = None,
        end: date | None = None,
        customer_id: str | None = None,
        product_id: str | None = None,
        order_id: str | None = None,
        limit: int = 20,
    ) -> list[OrderLineSummary]: ...


class ReturnRepository(Protocol):
    def next_return_id(self) -> str: ...

    def sum_returned_quantity(self, order_id: str, sku: str) -> int: ...

    def create(
        self,
        *,
        return_id: str,
        return_date: date,
        order_id: str,
        sku: str,
        quantity: int,
        condition: str,
        refund_amount: Decimal,
    ) -> None: ...

    def list_in_period(self, start: date, end: date) -> list[ReturnFact]: ...

    def list_return_records(
        self,
        *,
        start: date | None = None,
        end: date | None = None,
        order_id: str | None = None,
        customer_id: str | None = None,
        limit: int = 20,
    ) -> list[ReturnRecord]: ...


class SupplierRepository(Protocol):
    def list_catalog_for_product(self, product_id: str) -> list[SupplierCatalogRecord]: ...

    def find_by_name(self, name: str) -> str | None: ...

    def get_name(self, supplier_id: str) -> str | None: ...


class PurchaseOrderRepository(Protocol):
    def next_po_id(self) -> str: ...

    def create(
        self,
        *,
        po_id: str,
        supplier_id: str,
        product_id: str,
        qty_ordered: int,
        order_date: date,
    ) -> None: ...

    def lock_and_get(self, po_id: str) -> PurchaseOrderRecord: ...

    def receive(self, po_id: str, quantity: int) -> PurchaseOrderRecord: ...

    def list_in_period(self, start: date, end: date) -> list[PurchaseOrderFact]: ...

    def list_summaries(
        self,
        *,
        start: date | None = None,
        end: date | None = None,
        supplier_id: str | None = None,
        status: str | None = None,
        limit: int = 20,
    ) -> list[PurchaseOrderSummary]: ...


class IdempotencyRepository(Protocol):
    def get_result(self, key: str) -> dict | None: ...

    def store_result(self, key: str, *, command_type: str, result: dict) -> None: ...


class EventRepository(Protocol):
    def append_sale_created(
        self,
        event: SaleCreated,
        *,
        trace_id: str,
        turn_id: str | None = None,
    ) -> None: ...

    def append_return_processed(
        self,
        event: ReturnProcessed,
        *,
        trace_id: str,
        turn_id: str | None = None,
    ) -> None: ...

    def append_purchase_order_created(
        self,
        event: PurchaseOrderCreated,
        *,
        trace_id: str,
        turn_id: str | None = None,
    ) -> None: ...

    def append_purchase_order_received(
        self,
        event: PurchaseOrderReceived,
        *,
        trace_id: str,
        turn_id: str | None = None,
    ) -> None: ...

    def append_promotion_created(
        self,
        event: PromotionCreated,
        *,
        trace_id: str,
        turn_id: str | None = None,
    ) -> None: ...


class AnalyticsRepository(Protocol):
    def list_sales_velocity(self, start: date, end: date) -> list[ProductVelocityFact]: ...


class UnitOfWork(Protocol):
    products: ProductRepository
    customers: CustomerRepository
    promotions: PromotionRepository
    inventory: InventoryRepository
    orders: OrderRepository
    returns: ReturnRepository
    suppliers: SupplierRepository
    purchase_orders: PurchaseOrderRepository
    events: EventRepository
    analytics: AnalyticsRepository
    idempotency: IdempotencyRepository

    def transaction(self) -> AbstractContextManager[UnitOfWork]: ...


UnitOfWorkFactory = Callable[[], AbstractContextManager[UnitOfWork]]
