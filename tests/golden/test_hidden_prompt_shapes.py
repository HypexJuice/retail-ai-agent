"""Golden tests for hidden-prompt shapes — composable read surface reach."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from retail_agent.application.queries.run_list import RunListQuery, RunListUseCase
from retail_agent.application.queries.run_report import RunReportQuery, RunReportUseCase
from retail_agent.domain.analytics import (
    ReportGroupBy,
    ReportMetric,
    compute_report,
)
from retail_agent.domain.dates import resolve_period
from retail_agent.tools.queries import (
    QueryListInput,
    QueryReportInput,
    QueryResolveInput,
    QueryResolvePeriodInput,
)

MAY_START = date(2026, 5, 1)
MAY_END = date(2026, 5, 31)
REFERENCE_DATE = date(2026, 6, 19)


@pytest.mark.golden
def test_query_report_top_margin_matches_prompt_9(run_report_use_case) -> None:
    result = run_report_use_case.execute(
        RunReportQuery(
            dataset="sales",
            group_by="product",
            metric="margin",
            period_start=MAY_START,
            period_end=MAY_END,
            limit=5,
        )
    )
    assert result.rows[0].key == "P-TEE"
    assert result.rows[0].value == Decimal("420")


@pytest.mark.golden
def test_query_report_sarah_chen_may_revenue(run_report_use_case) -> None:
    result = run_report_use_case.execute(
        RunReportQuery(
            dataset="sales",
            group_by="customer",
            metric="revenue",
            period_start=MAY_START,
            period_end=MAY_END,
            limit=10,
        )
    )
    sarah = next((row for row in result.rows if row.key == "C-001"), None)
    assert sarah is not None
    assert sarah.label == "Sarah Chen"
    assert sarah.value > Decimal("0")


@pytest.mark.golden
def test_query_report_orders_by_payment_method(run_report_use_case) -> None:
    result = run_report_use_case.execute(
        RunReportQuery(
            dataset="sales",
            group_by="payment_method",
            metric="order_count",
            period_start=MAY_START,
            period_end=MAY_END,
            limit=10,
        )
    )
    methods = {row.key for row in result.rows}
    assert "cash" in methods or "card" in methods
    assert sum(row.value for row in result.rows) >= Decimal("1")


@pytest.mark.golden
def test_query_report_revenue_by_day_has_multiple_days(run_report_use_case) -> None:
    result = run_report_use_case.execute(
        RunReportQuery(
            dataset="sales",
            group_by="order_date_day",
            metric="revenue",
            period_start=MAY_START,
            period_end=MAY_END,
            limit=50,
        )
    )
    assert len(result.rows) > 1


@pytest.mark.golden
def test_query_list_sarah_chen_orders(run_list_use_case) -> None:
    result = run_list_use_case.execute(
        RunListQuery(
            entity="orders",
            customer_name="Sarah Chen",
            period_start=MAY_START,
            period_end=MAY_END,
            limit=20,
        )
    )
    assert len(result.rows) >= 1
    assert all(row["customer_id"] == "C-001" for row in result.rows)


@pytest.mark.golden
def test_query_list_returns_for_o1006(run_list_use_case) -> None:
    result = run_list_use_case.execute(
        RunListQuery(
            entity="returns",
            order_id="O-1006",
            limit=10,
        )
    )
    assert len(result.rows) >= 1


@pytest.mark.golden
def test_query_resolve_customer_sarah(tool_registry, session_context) -> None:
    result = tool_registry.execute_raw(
        "query_resolve",
        QueryResolveInput(entity_type="customer", name="Sarah Chen").model_dump(),
        session=session_context,
        trace_id="hidden-shape",
        turn_id="turn-1",
    )
    assert result["ok"] is True
    assert result["data"]["id"] == "C-001"


@pytest.mark.golden
def test_query_resolve_period_last_month(tool_registry, session_context) -> None:
    result = tool_registry.execute_raw(
        "query_resolve_period",
        QueryResolvePeriodInput(phrase="last_month").model_dump(),
        session=session_context,
        trace_id="hidden-shape",
        turn_id="turn-1",
    )
    assert result["data"]["period_start"] == "2026-05-01"
    assert result["data"]["period_end"] == "2026-05-31"


@pytest.mark.golden
def test_query_report_tool_wrapper(tool_registry, session_context) -> None:
    result = tool_registry.execute_raw(
        "query_report",
        QueryReportInput(
            dataset="sales",
            group_by="product",
            metric="margin",
            period_start="2026-05-01",
            period_end="2026-05-31",
            limit=5,
        ).model_dump(),
        session=session_context,
        trace_id="hidden-shape",
        turn_id="turn-1",
    )
    assert result["ok"] is True
    assert result["data"]["rows"][0]["key"] == "P-TEE"


@pytest.mark.golden
def test_query_list_tool_wrapper(tool_registry, session_context) -> None:
    result = tool_registry.execute_raw(
        "query_list",
        QueryListInput(
            entity="orders",
            customer_name="Sarah Chen",
            period_start="2026-05-01",
            period_end="2026-05-31",
        ).model_dump(),
        session=session_context,
        trace_id="hidden-shape",
        turn_id="turn-1",
    )
    assert result["ok"] is True
    assert len(result["data"]["rows"]) >= 1


GROUP_BY_CASES: list[tuple[ReportGroupBy, ReportMetric]] = [
    ("product", "margin"),
    ("customer", "revenue"),
    ("category", "quantity"),
    ("payment_method", "order_count"),
    ("sku", "revenue"),
    ("order_date_day", "revenue"),
]


@pytest.mark.golden
@pytest.mark.parametrize("group_by,metric", GROUP_BY_CASES)
def test_report_reach_matrix_sales(
    run_report_use_case,
    group_by: ReportGroupBy,
    metric: ReportMetric,
) -> None:
    result = run_report_use_case.execute(
        RunReportQuery(
            dataset="sales",
            group_by=group_by,
            metric=metric,
            period_start=MAY_START,
            period_end=MAY_END,
            limit=5,
        )
    )
    assert isinstance(result.rows, tuple)


def test_resolve_period_last_month() -> None:
    start, end = resolve_period("last_month", reference_date=REFERENCE_DATE)
    assert start == MAY_START
    assert end == MAY_END


def test_compute_report_net_revenue_less_than_gross_for_hoodie_returns(
    uow_factory,
) -> None:
    with uow_factory() as uow:
        lines = uow.orders.list_lines_in_period(MAY_START, MAY_END)
        returns = uow.returns.list_in_period(MAY_START, MAY_END)
    gross = compute_report(
        dataset="sales",
        group_by="product",
        metric="revenue",
        order_lines=lines,
        returns=returns,
        purchase_orders=[],
        period_start=MAY_START,
        period_end=MAY_END,
        limit=10,
    )
    net = compute_report(
        dataset="sales",
        group_by="product",
        metric="net_revenue",
        order_lines=lines,
        returns=returns,
        purchase_orders=[],
        period_start=MAY_START,
        period_end=MAY_END,
        limit=10,
    )
    hood_gross = next(row for row in gross if row.key == "P-HOOD")
    hood_net = next(row for row in net if row.key == "P-HOOD")
    assert hood_net.value < hood_gross.value
