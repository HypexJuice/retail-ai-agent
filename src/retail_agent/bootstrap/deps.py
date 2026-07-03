"""Dependency wiring — FastAPI-shaped DI for CLI and future HTTP layer."""

from retail_agent.adapters.persistence.database import get_session_factory
from retail_agent.adapters.persistence.unit_of_work import unit_of_work_factory
from retail_agent.application.commands.create_promotion import CreatePromotionUseCase
from retail_agent.application.commands.create_reorders import CreateReordersUseCase
from retail_agent.application.commands.create_return import CreateReturnUseCase
from retail_agent.application.commands.create_sale import CreateSaleUseCase
from retail_agent.application.commands.receive_purchase_order import (
    ReceivePurchaseOrderUseCase,
)
from retail_agent.application.queries.resolve_entity import ResolveEntityUseCase
from retail_agent.application.queries.run_list import RunListUseCase
from retail_agent.application.queries.run_report import RunReportUseCase
from retail_agent.application.queries.search_products import (
    ResolveProductSkuUseCase,
    SearchProductsUseCase,
)
from retail_agent.application.queries.stockout_risk import StockoutRiskUseCase
from retail_agent.application.queries.top_products_by_margin import (
    TopProductsByMarginUseCase,
)
from retail_agent.bootstrap.settings import Settings, get_settings

__all__ = [
    "Settings",
    "get_create_promotion_uc",
    "get_create_reorders_uc",
    "get_create_return_uc",
    "get_create_sale_uc",
    "get_orchestrator",
    "get_policy_gate",
    "get_receive_purchase_order_uc",
    "get_resolve_entity_uc",
    "get_resolve_product_sku_uc",
    "get_run_list_uc",
    "get_run_report_uc",
    "get_search_products_uc",
    "get_settings",
    "get_stockout_risk_uc",
    "get_tool_registry",
    "get_top_products_by_margin_uc",
    "get_uow_factory",
]


def get_uow_factory():
    return unit_of_work_factory(get_session_factory())


def get_create_sale_uc() -> CreateSaleUseCase:
    return CreateSaleUseCase(get_uow_factory())


def get_create_return_uc() -> CreateReturnUseCase:
    return CreateReturnUseCase(get_uow_factory())


def get_create_reorders_uc() -> CreateReordersUseCase:
    return CreateReordersUseCase(get_uow_factory())


def get_receive_purchase_order_uc() -> ReceivePurchaseOrderUseCase:
    return ReceivePurchaseOrderUseCase(get_uow_factory())


def get_create_promotion_uc() -> CreatePromotionUseCase:
    return CreatePromotionUseCase(get_uow_factory())


def get_search_products_uc() -> SearchProductsUseCase:
    return SearchProductsUseCase(get_uow_factory())


def get_resolve_product_sku_uc() -> ResolveProductSkuUseCase:
    return ResolveProductSkuUseCase(get_search_products_uc())


def get_run_report_uc() -> RunReportUseCase:
    return RunReportUseCase(get_uow_factory())


def get_run_list_uc() -> RunListUseCase:
    return RunListUseCase(get_uow_factory())


def get_resolve_entity_uc() -> ResolveEntityUseCase:
    return ResolveEntityUseCase(
        get_uow_factory(),
        get_search_products_uc(),
        get_resolve_product_sku_uc(),
    )


def get_top_products_by_margin_uc() -> TopProductsByMarginUseCase:
    return TopProductsByMarginUseCase(get_uow_factory())


def get_stockout_risk_uc() -> StockoutRiskUseCase:
    return StockoutRiskUseCase(get_uow_factory())


def get_tool_registry():
    from retail_agent.tools.registry import ToolRegistry

    return ToolRegistry(
        create_sale=get_create_sale_uc(),
        create_return=get_create_return_uc(),
        create_reorders=get_create_reorders_uc(),
        receive_po=get_receive_purchase_order_uc(),
        create_promotion=get_create_promotion_uc(),
        search_products=get_search_products_uc(),
        resolve_product_sku=get_resolve_product_sku_uc(),
        run_report=get_run_report_uc(),
        run_list=get_run_list_uc(),
        resolve_entity=get_resolve_entity_uc(),
        top_margin=get_top_products_by_margin_uc(),
        stockout_risk=get_stockout_risk_uc(),
        uow_factory=get_uow_factory(),
    )


def get_policy_gate():
    from retail_agent.tools.policy_gate import PolicyGate

    return PolicyGate()


def get_orchestrator(planner=None):
    from retail_agent.adapters.openai_planner import OpenAIPlanner
    from retail_agent.orchestration.orchestrator import Orchestrator

    if planner is None:
        planner = OpenAIPlanner()
    return Orchestrator(
        planner=planner,
        registry=get_tool_registry(),
        policy_gate=get_policy_gate(),
    )
