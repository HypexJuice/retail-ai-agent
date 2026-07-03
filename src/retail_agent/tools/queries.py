from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class QuerySearchProductsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_name: str | None = Field(
        default=None,
        description="Partial product name, e.g. 'hoodie' or 'Classic Tee'.",
    )
    color: str | None = Field(default=None, description="Variant color filter.")
    size: str | None = Field(
        default=None,
        description="Variant size filter, e.g. 'M' or 'medium'.",
    )


class QueryGetCustomerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Customer full name to look up.")


class QueryGetOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str = Field(
        description="Order ID, or 'last' for the most recent sale this session."
    )


class QueryGetInventoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: str


class QueryTopProductsByMarginInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period_start: str = Field(description="Inclusive period start YYYY-MM-DD.")
    period_end: str = Field(description="Inclusive period end YYYY-MM-DD.")
    limit: int = Field(default=5, ge=1, le=20)


class QueryStockoutRiskInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    velocity_start: str = Field(
        description="Start of sales velocity window YYYY-MM-DD."
    )
    velocity_end: str = Field(description="End of sales velocity window YYYY-MM-DD.")
    min_days_of_cover: int = Field(default=14, ge=1)


ReportDataset = Literal["sales", "returns", "purchase_orders"]
ReportGroupBy = Literal[
    "product",
    "customer",
    "category",
    "payment_method",
    "supplier",
    "sku",
    "order_date_day",
]
ReportMetric = Literal[
    "revenue",
    "net_revenue",
    "margin",
    "quantity",
    "order_count",
    "refund_total",
    "units_ordered",
    "po_cost",
]
ListEntity = Literal["orders", "order_lines", "returns", "purchase_orders"]
ResolveEntityType = Literal["customer", "product", "supplier"]


class QueryReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset: ReportDataset = Field(
        description="Fact set: sales (order lines), returns, or purchase_orders."
    )
    group_by: ReportGroupBy = Field(
        description=(
            "Dimension to group by. Use product for top-margin questions, customer for "
            "spend, supplier for PO totals (purchase_orders dataset only)."
        )
    )
    metric: ReportMetric = Field(
        description=(
            "Measure to aggregate. Examples: margin, revenue, order_count, units_ordered."
        )
    )
    period_start: str = Field(description="Inclusive period start YYYY-MM-DD.")
    period_end: str = Field(description="Inclusive period end YYYY-MM-DD.")
    limit: int = Field(default=10, ge=1, le=50)
    sort: Literal["asc", "desc"] = "desc"
    filter_customer_id: str | None = Field(
        default=None,
        description="Optional customer_id filter (use walk_in for walk-in sales).",
    )
    filter_product_id: str | None = Field(default=None)
    filter_supplier_id: str | None = Field(default=None)


class QueryListInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity: ListEntity = Field(
        description="Which records to list: orders, order_lines, returns, purchase_orders."
    )
    period_start: str | None = Field(default=None, description="Optional start YYYY-MM-DD.")
    period_end: str | None = Field(default=None, description="Optional end YYYY-MM-DD.")
    customer_id: str | None = Field(default=None)
    customer_name: str | None = Field(
        default=None,
        description="Resolve customer by name when customer_id is unknown.",
    )
    product_id: str | None = Field(default=None)
    supplier_id: str | None = Field(default=None)
    order_id: str | None = Field(default=None)
    status: str | None = Field(
        default=None,
        description="Purchase order status filter: open or closed.",
    )
    limit: int = Field(default=20, ge=1, le=100)


class QueryResolveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_type: ResolveEntityType = Field(
        description="Entity to resolve: customer, product, or supplier."
    )
    name: str = Field(description="Display name or product description to resolve.")
    color: str | None = Field(default=None, description="Product color filter.")
    size: str | None = Field(default=None, description="Product size filter.")


class QueryResolvePeriodInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phrase: str = Field(
        description="Relative period phrase such as last_month, this_month, last_30_days."
    )
