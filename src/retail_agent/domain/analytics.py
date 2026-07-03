from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from retail_agent.domain.dates import WALK_IN_KEY, WALK_IN_LABEL
from retail_agent.domain.pricing import COGS_BY_PRODUCT, paid_unit_price, round_half_up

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
ReportSort = Literal["asc", "desc"]


@dataclass(frozen=True, slots=True)
class OrderLineFact:
    sku: str
    product_id: str
    product_name: str
    quantity: int
    unit_price: Decimal
    order_discount_pct: int
    order_date: date
    order_id: str = ""
    customer_id: str | None = None
    category: str = ""
    payment_method: str = ""


@dataclass(frozen=True, slots=True)
class ReturnFact:
    sku: str
    product_id: str
    quantity: int
    condition: str
    refund_amount: Decimal
    return_date: date
    order_id: str = ""
    customer_id: str | None = None
    product_name: str = ""


@dataclass(frozen=True, slots=True)
class PurchaseOrderFact:
    po_id: str
    supplier_id: str
    product_id: str
    product_name: str
    qty_ordered: int
    unit_cost: Decimal
    order_date: date


@dataclass(frozen=True, slots=True)
class ProductMargin:
    product_id: str
    product_name: str
    revenue: Decimal
    cogs: Decimal

    @property
    def margin(self) -> Decimal:
        return round_half_up(self.revenue - self.cogs)


@dataclass(frozen=True, slots=True)
class ReportRow:
    key: str
    label: str
    value: Decimal


@dataclass(frozen=True, slots=True)
class VariantInventoryFact:
    sku: str
    product_id: str
    product_name: str
    on_hand_qty: int
    reorder_point: int


@dataclass(frozen=True, slots=True)
class ProductVelocityFact:
    product_id: str
    product_name: str
    units_sold: int


@dataclass(frozen=True, slots=True)
class StockoutRisk:
    product_id: str
    product_name: str
    total_on_hand: int
    reorder_point: int
    units_sold_window: int
    days_of_cover: Decimal | None
    below_reorder_point: bool
    low_days_of_cover: bool

    @property
    def flagged(self) -> bool:
        return self.below_reorder_point or self.low_days_of_cover


def line_revenue(line: OrderLineFact) -> Decimal:
    paid = paid_unit_price(line.unit_price, line.order_discount_pct)
    return round_half_up(paid * line.quantity)


def line_cogs(line: OrderLineFact) -> Decimal:
    return COGS_BY_PRODUCT[line.product_id] * line.quantity


def _customer_key(customer_id: str | None) -> str:
    return customer_id if customer_id else WALK_IN_KEY


def _line_group(line: OrderLineFact, group_by: ReportGroupBy) -> tuple[str, str]:
    if group_by == "product":
        return line.product_id, line.product_name
    if group_by == "customer":
        key = _customer_key(line.customer_id)
        return key, key
    if group_by == "category":
        return line.category, line.category
    if group_by == "payment_method":
        return line.payment_method, line.payment_method
    if group_by == "sku":
        return line.sku, line.sku
    if group_by == "order_date_day":
        iso = line.order_date.isoformat()
        return iso, iso
    raise ValueError(f"group_by {group_by!r} is not valid for sales dataset")


def _return_group(ret: ReturnFact, group_by: ReportGroupBy) -> tuple[str, str]:
    if group_by == "product":
        label = ret.product_name or ret.product_id
        return ret.product_id, label
    if group_by == "customer":
        key = _customer_key(ret.customer_id)
        return key, key
    if group_by == "sku":
        return ret.sku, ret.sku
    raise ValueError(f"group_by {group_by!r} is not valid for returns dataset")


def _po_group(po: PurchaseOrderFact, group_by: ReportGroupBy) -> tuple[str, str]:
    if group_by == "supplier":
        return po.supplier_id, po.supplier_id
    if group_by == "product":
        return po.product_id, po.product_name
    raise ValueError(f"group_by {group_by!r} is not valid for purchase_orders dataset")


def _apply_labels(rows: dict[str, ReportRow], label_map: dict[str, str]) -> list[ReportRow]:
    updated: list[ReportRow] = []
    for key, row in rows.items():
        label = label_map.get(key, row.label)
        if key == WALK_IN_KEY:
            label = WALK_IN_LABEL
        updated.append(ReportRow(key=key, label=label, value=row.value))
    return updated


def _sort_rows(rows: list[ReportRow], *, sort: ReportSort, limit: int) -> list[ReportRow]:
    reverse = sort == "desc"
    ordered = sorted(rows, key=lambda row: row.value, reverse=reverse)
    return ordered[:limit]


def compute_report(
    *,
    dataset: ReportDataset,
    group_by: ReportGroupBy,
    metric: ReportMetric,
    order_lines: list[OrderLineFact],
    returns: list[ReturnFact],
    purchase_orders: list[PurchaseOrderFact],
    period_start: date,
    period_end: date,
    limit: int = 10,
    sort: ReportSort = "desc",
    label_map: dict[str, str] | None = None,
    filter_customer_id: str | None = None,
    filter_product_id: str | None = None,
    filter_supplier_id: str | None = None,
) -> list[ReportRow]:
    label_map = label_map or {}

    if dataset == "sales":
        rows = _compute_sales_report(
            group_by=group_by,
            metric=metric,
            order_lines=order_lines,
            returns=returns,
            period_start=period_start,
            period_end=period_end,
            filter_customer_id=filter_customer_id,
            filter_product_id=filter_product_id,
        )
    elif dataset == "returns":
        rows = _compute_returns_report(
            group_by=group_by,
            metric=metric,
            returns=returns,
            period_start=period_start,
            period_end=period_end,
            filter_customer_id=filter_customer_id,
            filter_product_id=filter_product_id,
        )
    elif dataset == "purchase_orders":
        rows = _compute_po_report(
            group_by=group_by,
            metric=metric,
            purchase_orders=purchase_orders,
            period_start=period_start,
            period_end=period_end,
            filter_product_id=filter_product_id,
            filter_supplier_id=filter_supplier_id,
        )
    else:
        raise ValueError(f"Unknown dataset: {dataset}")

    labeled = _apply_labels(rows, label_map)
    return _sort_rows(labeled, sort=sort, limit=limit)


def _compute_sales_report(
    *,
    group_by: ReportGroupBy,
    metric: ReportMetric,
    order_lines: list[OrderLineFact],
    returns: list[ReturnFact],
    period_start: date,
    period_end: date,
    filter_customer_id: str | None,
    filter_product_id: str | None,
) -> dict[str, ReportRow]:
    if metric in {"units_ordered", "po_cost", "refund_total"}:
        raise ValueError(f"Metric {metric!r} is not valid for sales dataset")
    if group_by == "supplier":
        raise ValueError("group_by supplier is not valid for sales dataset")

    filtered_lines = [
        line
        for line in order_lines
        if period_start <= line.order_date <= period_end
        and (filter_product_id is None or line.product_id == filter_product_id)
        and (
            filter_customer_id is None
            or line.customer_id == filter_customer_id
            or (filter_customer_id == WALK_IN_KEY and line.customer_id is None)
        )
    ]
    filtered_returns = [
        ret
        for ret in returns
        if period_start <= ret.return_date <= period_end
        and (filter_product_id is None or ret.product_id == filter_product_id)
        and (
            filter_customer_id is None
            or ret.customer_id == filter_customer_id
            or (filter_customer_id == WALK_IN_KEY and ret.customer_id is None)
        )
    ]

    accum: dict[str, ReportRow] = {}
    order_ids: dict[str, set[str]] = {}

    for line in filtered_lines:
        key, label = _line_group(line, group_by)
        order_ids.setdefault(key, set()).add(line.order_id)
        existing = accum.get(key)
        if metric == "quantity":
            delta = Decimal(line.quantity)
        elif metric == "revenue":
            delta = line_revenue(line)
        elif metric in {"net_revenue", "margin"}:
            delta = line_revenue(line)
        elif metric == "order_count":
            delta = Decimal("0")
        else:
            raise ValueError(f"Metric {metric!r} is not valid for sales dataset")

        if existing is None:
            accum[key] = ReportRow(key=key, label=label, value=delta)
        elif metric != "order_count":
            accum[key] = ReportRow(key=key, label=label, value=existing.value + delta)

    if metric == "margin":
        cogs_by_key: dict[str, Decimal] = {}
        for line in filtered_lines:
            key, _ = _line_group(line, group_by)
            cogs_by_key[key] = cogs_by_key.get(key, Decimal("0.00")) + line_cogs(line)
        for ret in filtered_returns:
            key, _ = _return_group(ret, group_by)
            if key not in accum and group_by not in {"product", "customer", "sku"}:
                continue
            if group_by == "product" and ret.product_id != key:
                continue
            if group_by == "sku" and ret.sku != key:
                continue
            if group_by == "customer" and _customer_key(ret.customer_id) != key:
                continue
            row = accum.get(key)
            if row is None:
                accum[key] = ReportRow(key=key, label=key, value=-ret.refund_amount)
            else:
                accum[key] = ReportRow(key=key, label=row.label, value=row.value - ret.refund_amount)
            if ret.condition == "good":
                cogs_by_key[key] = cogs_by_key.get(key, Decimal("0.00")) - (
                    COGS_BY_PRODUCT[ret.product_id] * ret.quantity
                )
        for key, row in list(accum.items()):
            accum[key] = ReportRow(
                key=key,
                label=row.label,
                value=round_half_up(row.value - cogs_by_key.get(key, Decimal("0.00"))),
            )
    elif metric == "net_revenue":
        for ret in filtered_returns:
            key, label = _return_group(ret, group_by)
            row = accum.get(key)
            if row is None:
                accum[key] = ReportRow(
                    key=key,
                    label=label,
                    value=-ret.refund_amount,
                )
            else:
                accum[key] = ReportRow(
                    key=key,
                    label=row.label,
                    value=row.value - ret.refund_amount,
                )
    elif metric == "order_count":
        for key, ids in order_ids.items():
            _, label = _line_group(filtered_lines[0], group_by) if filtered_lines else (key, key)
            for line in filtered_lines:
                line_key, line_label = _line_group(line, group_by)
                if line_key == key:
                    label = line_label
                    break
            accum[key] = ReportRow(key=key, label=label, value=Decimal(len(ids)))

    return accum


def _compute_returns_report(
    *,
    group_by: ReportGroupBy,
    metric: ReportMetric,
    returns: list[ReturnFact],
    period_start: date,
    period_end: date,
    filter_customer_id: str | None,
    filter_product_id: str | None,
) -> dict[str, ReportRow]:
    if metric not in {"refund_total", "quantity"}:
        raise ValueError(f"Metric {metric!r} is not valid for returns dataset")

    filtered = [
        ret
        for ret in returns
        if period_start <= ret.return_date <= period_end
        and (filter_product_id is None or ret.product_id == filter_product_id)
        and (
            filter_customer_id is None
            or ret.customer_id == filter_customer_id
            or (filter_customer_id == WALK_IN_KEY and ret.customer_id is None)
        )
    ]
    accum: dict[str, ReportRow] = {}
    for ret in filtered:
        key, label = _return_group(ret, group_by)
        delta = ret.refund_amount if metric == "refund_total" else Decimal(ret.quantity)
        existing = accum.get(key)
        if existing is None:
            accum[key] = ReportRow(key=key, label=label, value=delta)
        else:
            accum[key] = ReportRow(key=key, label=label, value=existing.value + delta)
    return accum


def _compute_po_report(
    *,
    group_by: ReportGroupBy,
    metric: ReportMetric,
    purchase_orders: list[PurchaseOrderFact],
    period_start: date,
    period_end: date,
    filter_product_id: str | None,
    filter_supplier_id: str | None,
) -> dict[str, ReportRow]:
    if metric not in {"units_ordered", "po_cost"}:
        raise ValueError(f"Metric {metric!r} is not valid for purchase_orders dataset")

    filtered = [
        po
        for po in purchase_orders
        if period_start <= po.order_date <= period_end
        and (filter_product_id is None or po.product_id == filter_product_id)
        and (filter_supplier_id is None or po.supplier_id == filter_supplier_id)
    ]
    accum: dict[str, ReportRow] = {}
    for po in filtered:
        key, label = _po_group(po, group_by)
        delta = (
            Decimal(po.qty_ordered)
            if metric == "units_ordered"
            else round_half_up(po.unit_cost * po.qty_ordered)
        )
        existing = accum.get(key)
        if existing is None:
            accum[key] = ReportRow(key=key, label=label, value=delta)
        else:
            accum[key] = ReportRow(key=key, label=label, value=existing.value + delta)
    return accum


def compute_product_margins(
    order_lines: list[OrderLineFact],
    returns: list[ReturnFact],
    *,
    period_start: date,
    period_end: date,
) -> list[ProductMargin]:
    """Margin by product for orders/returns in [period_start, period_end] inclusive."""
    margins: dict[str, ProductMargin] = {}

    for line in order_lines:
        if line.order_date < period_start or line.order_date > period_end:
            continue
        revenue = line_revenue(line)
        cogs = line_cogs(line)
        existing = margins.get(line.product_id)
        if existing is None:
            margins[line.product_id] = ProductMargin(
                product_id=line.product_id,
                product_name=line.product_name,
                revenue=revenue,
                cogs=cogs,
            )
        else:
            margins[line.product_id] = ProductMargin(
                product_id=line.product_id,
                product_name=line.product_name,
                revenue=existing.revenue + revenue,
                cogs=existing.cogs + cogs,
            )

    for ret in returns:
        if ret.return_date < period_start or ret.return_date > period_end:
            continue
        existing = margins.get(ret.product_id)
        if existing is None:
            existing = ProductMargin(
                product_id=ret.product_id,
                product_name=ret.product_name or ret.product_id,
                revenue=Decimal("0.00"),
                cogs=Decimal("0.00"),
            )
        revenue = existing.revenue - ret.refund_amount
        cogs = existing.cogs
        if ret.condition == "good":
            cogs -= COGS_BY_PRODUCT[ret.product_id] * ret.quantity
        margins[ret.product_id] = ProductMargin(
            product_id=ret.product_id,
            product_name=existing.product_name,
            revenue=revenue,
            cogs=cogs,
        )

    return sorted(margins.values(), key=lambda row: row.margin, reverse=True)


def compute_days_of_cover(total_on_hand: int, units_sold_window: int) -> Decimal | None:
    if units_sold_window <= 0:
        return None
    daily_velocity = Decimal(units_sold_window) / Decimal("30")
    return round_half_up(Decimal(total_on_hand) / daily_velocity, 2)


def assess_stockout_risk(
    inventory: list[VariantInventoryFact],
    velocity: list[ProductVelocityFact],
    *,
    min_days_of_cover: int = 14,
) -> list[StockoutRisk]:
    velocity_by_product = {row.product_id: row for row in velocity}
    grouped: dict[str, list[VariantInventoryFact]] = {}
    for row in inventory:
        grouped.setdefault(row.product_id, []).append(row)

    risks: list[StockoutRisk] = []
    for product_id, variants in grouped.items():
        total_on_hand = sum(variant.on_hand_qty for variant in variants)
        reorder_point = max(variant.reorder_point for variant in variants)
        velocity_row = velocity_by_product.get(product_id)
        units_sold = velocity_row.units_sold if velocity_row else 0
        product_name = variants[0].product_name
        days = compute_days_of_cover(total_on_hand, units_sold)
        below_reorder = total_on_hand <= reorder_point
        low_cover = days is not None and days < Decimal(min_days_of_cover)
        if below_reorder or low_cover:
            risks.append(
                StockoutRisk(
                    product_id=product_id,
                    product_name=product_name,
                    total_on_hand=total_on_hand,
                    reorder_point=reorder_point,
                    units_sold_window=units_sold,
                    days_of_cover=days,
                    below_reorder_point=below_reorder,
                    low_days_of_cover=low_cover,
                )
            )
    return sorted(risks, key=lambda row: row.product_id)
