"""Initial schema: catalog, operational, and infrastructure tables."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("product_id", sa.String(length=16), nullable=False),
        sa.Column("product_name", sa.String(length=128), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("retail_price", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.PrimaryKeyConstraint("product_id"),
    )
    op.create_table(
        "customers",
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("email", sa.String(length=256), nullable=False),
        sa.Column("joined_date", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("customer_id"),
    )
    op.create_table(
        "suppliers",
        sa.Column("supplier_id", sa.String(length=16), nullable=False),
        sa.Column("supplier_name", sa.String(length=128), nullable=False),
        sa.PrimaryKeyConstraint("supplier_id"),
    )
    op.create_table(
        "promotions",
        sa.Column("promo_id", sa.String(length=16), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "type",
            sa.Enum("percent_off", name="promotion_type", native_enum=False),
            nullable=False,
        ),
        sa.Column("value", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column(
            "scope_type",
            sa.Enum("product", "category", name="promotion_scope_type", native_enum=False),
            nullable=False,
        ),
        sa.Column("scope_ref", sa.String(length=32), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("promo_id"),
    )
    op.create_index(
        "ix_promotions_scope_dates",
        "promotions",
        ["scope_type", "scope_ref", "start_date", "end_date"],
        unique=False,
    )
    op.create_table(
        "agent_sessions",
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("context", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("session_id"),
    )
    op.create_table(
        "domain_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("trace_id", sa.String(length=64), nullable=False),
        sa.Column("turn_id", sa.String(length=64), nullable=True),
        sa.Column("aggregate_type", sa.String(length=64), nullable=False),
        sa.Column("aggregate_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_domain_events_trace_id", "domain_events", ["trace_id"], unique=False)
    op.create_index(
        "ix_domain_events_aggregate",
        "domain_events",
        ["aggregate_type", "aggregate_id"],
        unique=False,
    )
    op.create_table(
        "idempotency_keys",
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column("command_type", sa.String(length=64), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_table(
        "product_variants",
        sa.Column("sku", sa.String(length=32), nullable=False),
        sa.Column("product_id", sa.String(length=16), nullable=False),
        sa.Column("color", sa.String(length=32), nullable=True),
        sa.Column("size", sa.String(length=8), nullable=True),
        sa.ForeignKeyConstraint(["product_id"], ["products.product_id"]),
        sa.PrimaryKeyConstraint("sku"),
    )
    op.create_table(
        "supplier_catalog",
        sa.Column("supplier_id", sa.String(length=16), nullable=False),
        sa.Column("product_id", sa.String(length=16), nullable=False),
        sa.Column("unit_cost", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("lead_time_days", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["product_id"], ["products.product_id"]),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.supplier_id"]),
        sa.PrimaryKeyConstraint("supplier_id", "product_id"),
    )
    op.create_table(
        "orders",
        sa.Column("order_id", sa.String(length=16), nullable=False),
        sa.Column("order_date", sa.Date(), nullable=False),
        sa.Column("customer_id", sa.String(length=16), nullable=True),
        sa.Column("order_discount_pct", sa.Integer(), nullable=False),
        sa.Column(
            "payment_method",
            sa.Enum("cash", "card", name="payment_method", native_enum=False),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.customer_id"]),
        sa.PrimaryKeyConstraint("order_id"),
    )
    op.create_index("ix_orders_order_date", "orders", ["order_date"], unique=False)
    op.create_table(
        "purchase_orders",
        sa.Column("po_id", sa.String(length=16), nullable=False),
        sa.Column("supplier_id", sa.String(length=16), nullable=False),
        sa.Column("product_id", sa.String(length=16), nullable=False),
        sa.Column("qty_ordered", sa.Integer(), nullable=False),
        sa.Column("qty_received", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("open", "closed", name="purchase_order_status", native_enum=False),
            nullable=False,
        ),
        sa.Column("order_date", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(["product_id"], ["products.product_id"]),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.supplier_id"]),
        sa.PrimaryKeyConstraint("po_id"),
    )
    op.create_table(
        "inventory",
        sa.Column("sku", sa.String(length=32), nullable=False),
        sa.Column("on_hand_qty", sa.Integer(), nullable=False),
        sa.Column("reorder_point", sa.Integer(), nullable=False),
        sa.Column("reorder_qty", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["sku"], ["product_variants.sku"]),
        sa.PrimaryKeyConstraint("sku"),
    )
    op.create_table(
        "order_lines",
        sa.Column("order_id", sa.String(length=16), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("sku", sa.String(length=32), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"]),
        sa.ForeignKeyConstraint(["sku"], ["product_variants.sku"]),
        sa.PrimaryKeyConstraint("order_id", "line_no"),
    )
    op.create_index(
        "ix_order_lines_sku_order_id",
        "order_lines",
        ["sku", "order_id"],
        unique=False,
    )
    op.create_table(
        "returns",
        sa.Column("return_id", sa.String(length=16), nullable=False),
        sa.Column("return_date", sa.Date(), nullable=False),
        sa.Column("order_id", sa.String(length=16), nullable=False),
        sa.Column("sku", sa.String(length=32), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column(
            "condition",
            sa.Enum("good", "damaged", name="return_condition", native_enum=False),
            nullable=False,
        ),
        sa.Column("refund_amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"]),
        sa.ForeignKeyConstraint(["sku"], ["product_variants.sku"]),
        sa.PrimaryKeyConstraint("return_id"),
    )
    op.create_index("ix_returns_order_id_sku", "returns", ["order_id", "sku"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_returns_order_id_sku", table_name="returns")
    op.drop_table("returns")
    op.drop_index("ix_order_lines_sku_order_id", table_name="order_lines")
    op.drop_table("order_lines")
    op.drop_table("inventory")
    op.drop_table("purchase_orders")
    op.drop_index("ix_orders_order_date", table_name="orders")
    op.drop_table("orders")
    op.drop_table("supplier_catalog")
    op.drop_table("product_variants")
    op.drop_table("idempotency_keys")
    op.drop_index("ix_domain_events_aggregate", table_name="domain_events")
    op.drop_index("ix_domain_events_trace_id", table_name="domain_events")
    op.drop_table("domain_events")
    op.drop_table("agent_sessions")
    op.drop_index("ix_promotions_scope_dates", table_name="promotions")
    op.drop_table("promotions")
    op.drop_table("suppliers")
    op.drop_table("customers")
    op.drop_table("products")
