from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from retail_agent.domain.analytics import (
    ReportDataset,
    ReportGroupBy,
    ReportMetric,
    ReportRow,
    ReportSort,
    compute_report,
)
from retail_agent.domain.dates import WALK_IN_KEY
from retail_agent.ports.unit_of_work import UnitOfWorkFactory


@dataclass(frozen=True, slots=True)
class RunReportQuery:
    dataset: ReportDataset
    group_by: ReportGroupBy
    metric: ReportMetric
    period_start: date
    period_end: date
    limit: int = 10
    sort: ReportSort = "desc"
    filter_customer_id: str | None = None
    filter_product_id: str | None = None
    filter_supplier_id: str | None = None


@dataclass(frozen=True, slots=True)
class ReportResultRow:
    rank: int
    key: str
    label: str
    value: Decimal


@dataclass(frozen=True, slots=True)
class RunReportResult:
    rows: tuple[ReportResultRow, ...]


class RunReportUseCase:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, query: RunReportQuery) -> RunReportResult:
        with self._uow_factory() as uow:
            order_lines = uow.orders.list_lines_in_period(
                query.period_start,
                query.period_end,
            )
            returns = uow.returns.list_in_period(
                query.period_start,
                query.period_end,
            )
            purchase_orders = uow.purchase_orders.list_in_period(
                query.period_start,
                query.period_end,
            )
            label_map = self._build_label_map(
                uow,
                group_by=query.group_by,
                order_lines=order_lines,
                returns=returns,
                purchase_orders=purchase_orders,
            )
            rows = compute_report(
                dataset=query.dataset,
                group_by=query.group_by,
                metric=query.metric,
                order_lines=order_lines,
                returns=returns,
                purchase_orders=purchase_orders,
                period_start=query.period_start,
                period_end=query.period_end,
                limit=query.limit,
                sort=query.sort,
                label_map=label_map,
                filter_customer_id=query.filter_customer_id,
                filter_product_id=query.filter_product_id,
                filter_supplier_id=query.filter_supplier_id,
            )
            return RunReportResult(
                rows=tuple(
                    ReportResultRow(
                        rank=index,
                        key=row.key,
                        label=row.label,
                        value=row.value,
                    )
                    for index, row in enumerate(rows, start=1)
                )
            )

    def _build_label_map(self, uow, *, group_by: ReportGroupBy, order_lines, returns, purchase_orders) -> dict[str, str]:
        keys: set[str] = set()
        if group_by == "customer":
            for line in order_lines:
                keys.add(line.customer_id or WALK_IN_KEY)
            for ret in returns:
                keys.add(ret.customer_id or WALK_IN_KEY)
            labels = {}
            for key in keys:
                if key == WALK_IN_KEY:
                    labels[key] = "Walk-in"
                else:
                    name = uow.customers.get_name(key)
                    labels[key] = name or key
            return labels
        if group_by == "supplier":
            labels = {}
            for po in purchase_orders:
                name = uow.suppliers.get_name(po.supplier_id)
                labels[po.supplier_id] = name or po.supplier_id
            return labels
        return {}
