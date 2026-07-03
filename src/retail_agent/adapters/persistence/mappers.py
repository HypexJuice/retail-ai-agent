from __future__ import annotations

from retail_agent.adapters.persistence.models import (
    Promotion as PromotionModel,
)
from retail_agent.domain.events import SaleCreated
from retail_agent.domain.pricing import (
    ProductRef,
    Promotion,
    PromotionScopeType,
    PromotionType,
)


def product_ref_from_row(*, product_id: str, category: str, retail_price) -> ProductRef:
    return ProductRef(
        product_id=product_id,
        category=category,
        retail_price=retail_price,
    )


def promotion_from_model(model: PromotionModel) -> Promotion:
    scope_type = PromotionScopeType(model.scope_type.value)
    promo_type = PromotionType(model.type.value)
    return Promotion(
        promo_id=model.promo_id,
        type=promo_type,
        value=model.value,
        scope_type=scope_type,
        scope_ref=model.scope_ref,
        start_date=model.start_date,
        end_date=model.end_date,
    )


def sale_created_to_payload(event: SaleCreated) -> dict:
    return {
        "order_id": event.order_id,
        "order_date": event.order_date.isoformat(),
        "customer_id": event.customer_id,
        "payment_method": event.payment_method,
        "order_discount_pct": event.order_discount_pct,
        "total": str(event.total),
        "lines": [
            {
                "sku": line.sku,
                "quantity": line.quantity,
                "unit_price": str(line.unit_price),
                "line_total": str(line.line_total),
            }
            for line in event.lines
        ],
    }
