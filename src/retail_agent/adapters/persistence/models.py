from __future__ import annotations

import enum
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class PaymentMethod(str, enum.Enum):
    CASH = "cash"
    CARD = "card"


class ReturnCondition(str, enum.Enum):
    GOOD = "good"
    DAMAGED = "damaged"


class PromotionType(str, enum.Enum):
    PERCENT_OFF = "percent_off"


class PromotionScopeType(str, enum.Enum):
    PRODUCT = "product"
    CATEGORY = "category"


class PurchaseOrderStatus(str, enum.Enum):
    OPEN = "open"
    CLOSED = "closed"


class Product(Base):
    __tablename__ = "products"

    product_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    product_name: Mapped[str] = mapped_column(String(128), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    retail_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    variants: Mapped[list[ProductVariant]] = relationship(back_populates="product")


class ProductVariant(Base):
    __tablename__ = "product_variants"

    sku: Mapped[str] = mapped_column(String(32), primary_key=True)
    product_id: Mapped[str] = mapped_column(
        ForeignKey("products.product_id"), nullable=False
    )
    color: Mapped[str | None] = mapped_column(String(32))
    size: Mapped[str | None] = mapped_column(String(8))

    product: Mapped[Product] = relationship(back_populates="variants")
    inventory: Mapped[InventoryLevel | None] = relationship(back_populates="variant")


class Customer(Base):
    __tablename__ = "customers"

    customer_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    email: Mapped[str] = mapped_column(String(256), nullable=False)
    joined_date: Mapped[date] = mapped_column(Date, nullable=False)

    orders: Mapped[list[Order]] = relationship(back_populates="customer")


class Supplier(Base):
    __tablename__ = "suppliers"

    supplier_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    supplier_name: Mapped[str] = mapped_column(String(128), nullable=False)

    catalog_entries: Mapped[list[SupplierCatalogEntry]] = relationship(
        back_populates="supplier"
    )
    purchase_orders: Mapped[list[PurchaseOrder]] = relationship(
        back_populates="supplier"
    )


class SupplierCatalogEntry(Base):
    __tablename__ = "supplier_catalog"

    supplier_id: Mapped[str] = mapped_column(
        ForeignKey("suppliers.supplier_id"), primary_key=True
    )
    product_id: Mapped[str] = mapped_column(
        ForeignKey("products.product_id"), primary_key=True
    )
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False)

    supplier: Mapped[Supplier] = relationship(back_populates="catalog_entries")
    product: Mapped[Product] = relationship()


class InventoryLevel(Base):
    __tablename__ = "inventory"

    sku: Mapped[str] = mapped_column(
        ForeignKey("product_variants.sku"), primary_key=True
    )
    on_hand_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    reorder_point: Mapped[int] = mapped_column(Integer, nullable=False)
    reorder_qty: Mapped[int] = mapped_column(Integer, nullable=False)

    variant: Mapped[ProductVariant] = relationship(back_populates="inventory")


class Order(Base):
    __tablename__ = "orders"

    order_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    customer_id: Mapped[str | None] = mapped_column(
        ForeignKey("customers.customer_id")
    )
    order_discount_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payment_method: Mapped[PaymentMethod] = mapped_column(
        Enum(PaymentMethod, name="payment_method", native_enum=False),
        nullable=False,
    )

    customer: Mapped[Customer | None] = relationship(back_populates="orders")
    lines: Mapped[list[OrderLine]] = relationship(back_populates="order")
    returns: Mapped[list[Return]] = relationship(back_populates="order")

    __table_args__ = (Index("ix_orders_order_date", "order_date"),)


class OrderLine(Base):
    __tablename__ = "order_lines"

    order_id: Mapped[str] = mapped_column(
        ForeignKey("orders.order_id"), primary_key=True
    )
    line_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    sku: Mapped[str] = mapped_column(
        ForeignKey("product_variants.sku"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    order: Mapped[Order] = relationship(back_populates="lines")

    __table_args__ = (Index("ix_order_lines_sku_order_id", "sku", "order_id"),)


class Return(Base):
    __tablename__ = "returns"

    return_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    return_date: Mapped[date] = mapped_column(Date, nullable=False)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"), nullable=False)
    sku: Mapped[str] = mapped_column(
        ForeignKey("product_variants.sku"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    condition: Mapped[ReturnCondition] = mapped_column(
        Enum(ReturnCondition, name="return_condition", native_enum=False),
        nullable=False,
    )
    refund_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    order: Mapped[Order] = relationship(back_populates="returns")

    __table_args__ = (Index("ix_returns_order_id_sku", "order_id", "sku"),)


class Promotion(Base):
    __tablename__ = "promotions"

    promo_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[PromotionType] = mapped_column(
        Enum(PromotionType, name="promotion_type", native_enum=False),
        nullable=False,
    )
    value: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    scope_type: Mapped[PromotionScopeType] = mapped_column(
        Enum(PromotionScopeType, name="promotion_scope_type", native_enum=False),
        nullable=False,
    )
    scope_ref: Mapped[str] = mapped_column(String(32), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)

    __table_args__ = (
        Index(
            "ix_promotions_scope_dates",
            "scope_type",
            "scope_ref",
            "start_date",
            "end_date",
        ),
    )


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    po_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    supplier_id: Mapped[str] = mapped_column(
        ForeignKey("suppliers.supplier_id"), nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        ForeignKey("products.product_id"), nullable=False
    )
    qty_ordered: Mapped[int] = mapped_column(Integer, nullable=False)
    qty_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[PurchaseOrderStatus] = mapped_column(
        Enum(PurchaseOrderStatus, name="purchase_order_status", native_enum=False),
        nullable=False,
        default=PurchaseOrderStatus.OPEN,
    )
    order_date: Mapped[date] = mapped_column(Date, nullable=False)

    supplier: Mapped[Supplier] = relationship(back_populates="purchase_orders")
    product: Mapped[Product] = relationship()


class DomainEvent(Base):
    __tablename__ = "domain_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    turn_id: Mapped[str | None] = mapped_column(String(64))
    aggregate_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        Index("ix_domain_events_trace_id", "trace_id"),
        Index("ix_domain_events_aggregate", "aggregate_type", "aggregate_id"),
    )


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    command_type: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AgentSession(Base):
    __tablename__ = "agent_sessions"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
