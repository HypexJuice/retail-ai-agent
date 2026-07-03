from __future__ import annotations

from contextlib import contextmanager

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from retail_agent.adapters.persistence.database import get_engine
from retail_agent.adapters.persistence.models import InventoryLevel
from retail_agent.adapters.persistence.seed import reset_to_seed_state
from retail_agent.adapters.persistence.unit_of_work import SqlAlchemyUnitOfWork
from retail_agent.application.commands.create_promotion import CreatePromotionUseCase
from retail_agent.application.commands.create_reorders import CreateReordersUseCase
from retail_agent.application.commands.create_return import CreateReturnUseCase
from retail_agent.application.commands.create_sale import CreateSaleUseCase
from retail_agent.application.commands.receive_purchase_order import (
    ReceivePurchaseOrderUseCase,
)
from retail_agent.application.queries.search_products import (
    ResolveProductSkuUseCase,
    SearchProductsUseCase,
)
from retail_agent.application.queries.stockout_risk import StockoutRiskUseCase
from retail_agent.application.queries.top_products_by_margin import (
    TopProductsByMarginUseCase,
)


@pytest.fixture(scope="session")
def db_engine():
    engine = get_engine()
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            product_count = connection.execute(
                text("SELECT COUNT(*) FROM products")
            ).scalar_one()
            if product_count == 0:
                pytest.skip("Database is empty — run bootstrap seed first")
    except Exception as exc:
        pytest.skip(f"Postgres unavailable: {exc}")
    reset_to_seed_state()
    return engine


@pytest.fixture
def db_session(db_engine):
    connection = db_engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def uow_factory(db_session: Session):
    uow = SqlAlchemyUnitOfWork(db_session, commit=False)

    @contextmanager
    def factory():
        with uow.transaction():
            yield uow

    return factory


@pytest.fixture
def create_sale_use_case(uow_factory) -> CreateSaleUseCase:
    return CreateSaleUseCase(uow_factory)


@pytest.fixture
def create_return_use_case(uow_factory) -> CreateReturnUseCase:
    return CreateReturnUseCase(uow_factory)


@pytest.fixture
def create_reorders_use_case(uow_factory) -> CreateReordersUseCase:
    return CreateReordersUseCase(uow_factory)


@pytest.fixture
def receive_purchase_order_use_case(uow_factory) -> ReceivePurchaseOrderUseCase:
    return ReceivePurchaseOrderUseCase(uow_factory)


@pytest.fixture
def create_promotion_use_case(uow_factory) -> CreatePromotionUseCase:
    return CreatePromotionUseCase(uow_factory)


@pytest.fixture
def search_products_use_case(uow_factory) -> SearchProductsUseCase:
    return SearchProductsUseCase(uow_factory)


@pytest.fixture
def resolve_product_sku_use_case(search_products_use_case) -> ResolveProductSkuUseCase:
    return ResolveProductSkuUseCase(search_products_use_case)


@pytest.fixture
def run_report_use_case(uow_factory) -> RunReportUseCase:
    from retail_agent.application.queries.run_report import RunReportUseCase

    return RunReportUseCase(uow_factory)


@pytest.fixture
def run_list_use_case(uow_factory) -> RunListUseCase:
    from retail_agent.application.queries.run_list import RunListUseCase

    return RunListUseCase(uow_factory)


@pytest.fixture
def resolve_entity_use_case(
    uow_factory,
    search_products_use_case,
    resolve_product_sku_use_case,
) -> ResolveEntityUseCase:
    from retail_agent.application.queries.resolve_entity import ResolveEntityUseCase

    return ResolveEntityUseCase(
        uow_factory,
        search_products_use_case,
        resolve_product_sku_use_case,
    )


@pytest.fixture
def top_products_by_margin_use_case(uow_factory) -> TopProductsByMarginUseCase:
    return TopProductsByMarginUseCase(uow_factory)


@pytest.fixture
def stockout_risk_use_case(uow_factory) -> StockoutRiskUseCase:
    return StockoutRiskUseCase(uow_factory)


@pytest.fixture
def tool_registry(db_session, uow_factory):
    from retail_agent.application.commands.create_promotion import CreatePromotionUseCase
    from retail_agent.application.commands.create_reorders import CreateReordersUseCase
    from retail_agent.application.commands.create_return import CreateReturnUseCase
    from retail_agent.application.commands.create_sale import CreateSaleUseCase
    from retail_agent.application.commands.receive_purchase_order import (
        ReceivePurchaseOrderUseCase,
    )
    from retail_agent.application.queries.search_products import SearchProductsUseCase
    from retail_agent.application.queries.resolve_entity import ResolveEntityUseCase
    from retail_agent.application.queries.run_list import RunListUseCase
    from retail_agent.application.queries.run_report import RunReportUseCase
    from retail_agent.application.queries.stockout_risk import StockoutRiskUseCase
    from retail_agent.application.queries.top_products_by_margin import (
        TopProductsByMarginUseCase,
    )
    from retail_agent.orchestration.session import SessionContext
    from retail_agent.tools.registry import ToolRegistry

    return ToolRegistry(
        create_sale=CreateSaleUseCase(uow_factory),
        create_return=CreateReturnUseCase(uow_factory),
        create_reorders=CreateReordersUseCase(uow_factory),
        receive_po=ReceivePurchaseOrderUseCase(uow_factory),
        create_promotion=CreatePromotionUseCase(uow_factory),
        search_products=SearchProductsUseCase(uow_factory),
        resolve_product_sku=ResolveProductSkuUseCase(SearchProductsUseCase(uow_factory)),
        run_report=RunReportUseCase(uow_factory),
        run_list=RunListUseCase(uow_factory),
        resolve_entity=ResolveEntityUseCase(
            uow_factory,
            SearchProductsUseCase(uow_factory),
            ResolveProductSkuUseCase(SearchProductsUseCase(uow_factory)),
        ),
        top_margin=TopProductsByMarginUseCase(uow_factory),
        stockout_risk=StockoutRiskUseCase(uow_factory),
        uow_factory=uow_factory,
    )


@pytest.fixture
def session_context():
    from datetime import date

    from retail_agent.orchestration.session import SessionContext

    return SessionContext(reference_date=date(2026, 6, 19))


@pytest.fixture
def inventory_qty(db_session: Session):
    def _get(sku: str) -> int:
        qty = db_session.scalar(
            select(InventoryLevel.on_hand_qty).where(InventoryLevel.sku == sku)
        )
        if qty is None:
            raise LookupError(f"Missing inventory for {sku}")
        return qty

    return _get
