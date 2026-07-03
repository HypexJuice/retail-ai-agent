from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SaleLineInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: str | None = Field(
        default=None,
        description="Sellable unit SKU code. Omit when using product_name/color/size.",
    )
    product_name: str | None = Field(
        default=None,
        description="Product description to resolve to a SKU when sku is omitted.",
    )
    color: str | None = Field(default=None, description="Variant color when resolving product.")
    size: str | None = Field(default=None, description="Variant size when resolving product.")
    quantity: int = Field(gt=0, description="Units to sell.")


class CmdCreateSaleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SaleLineInput] = Field(min_length=1)
    order_date: str = Field(description="Sale date in YYYY-MM-DD format.")
    payment_method: Literal["cash", "card"]
    customer_id: str | None = Field(
        default=None,
        description="Customer ID if known; omit for walk-in sales.",
    )
    customer_name: str | None = Field(
        default=None,
        description="Customer full name to look up when customer_id is unknown.",
    )
    order_discount_pct: int = Field(
        default=0,
        ge=0,
        le=100,
        description=(
            "Whole-order percent discount applied on top of each line's unit_price "
            "(after any active promotions). Use 0 unless the customer gets an extra "
            "order-wide discount. Never use this to apply item promotions — those "
            "come from cmd_create_promotion automatically at sale time."
        ),
    )


class CmdCreateReturnInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str = Field(
        description="Original order ID, or 'last' for the most recent sale this session."
    )
    sku: str
    quantity: int = Field(gt=0)
    condition: Literal["good", "damaged"]
    return_date: str = Field(description="Return date in YYYY-MM-DD format.")


class CmdCreatePromotionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str
    value: str = Field(description="Percentage off as a decimal string, e.g. '20'.")
    scope_type: Literal["product", "category"]
    scope_ref: str = Field(
        description=(
            "Product id (P-HOOD, P-TEE, …) or category (apparel, goods). "
            "Product names like 'hoodie' are accepted."
        ),
    )
    start_date: str
    end_date: str
    promo_type: Literal["percent_off"] = "percent_off"


class CmdCreateReordersInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_date: str = Field(description="Purchase order date in YYYY-MM-DD format.")


class CmdReceivePurchaseOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    po_id: str = Field(description="Purchase order ID, or 'last' for the latest PO this session.")
    quantity_received: int = Field(gt=0)
    receive_date: str
