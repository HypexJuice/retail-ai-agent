from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from retail_agent.application.commands.create_promotion import (
    CreatePromotionCommand,
    CreatePromotionUseCase,
)
from retail_agent.application.commands.create_reorders import (
    CreateReordersCommand,
    CreateReordersUseCase,
)
from retail_agent.application.commands.create_return import (
    CreateReturnCommand,
    CreateReturnUseCase,
)
from retail_agent.application.commands.create_sale import (
    CreateSaleCommand,
    CreateSaleUseCase,
    SaleLineCommand,
)
from retail_agent.application.commands.receive_purchase_order import (
    ReceivePurchaseOrderCommand,
    ReceivePurchaseOrderUseCase,
)

from retail_agent.application.queries.resolve_entity import (
    ResolveEntityQuery,
    ResolveEntityUseCase,
)
from retail_agent.application.queries.run_list import RunListQuery, RunListUseCase
from retail_agent.application.queries.run_report import RunReportQuery, RunReportUseCase
from retail_agent.application.queries.search_products import (
    ResolveProductSkuUseCase,
    SearchProductsQuery,
    SearchProductsUseCase,
)
from retail_agent.application.queries.stockout_risk import (
    StockoutRiskQuery,
    StockoutRiskUseCase,
)
from retail_agent.application.queries.top_products_by_margin import (
    TopProductsByMarginQuery,
    TopProductsByMarginUseCase,
)
from retail_agent.domain.dates import resolve_period
from retail_agent.domain.exceptions import AmbiguityError, ProductNotFoundError
from retail_agent.domain.pricing import paid_unit_price, round_half_up
from retail_agent.orchestration.session import SessionContext
from retail_agent.ports.unit_of_work import UnitOfWorkFactory
from retail_agent.tools.commands import (
    CmdCreatePromotionInput,
    CmdCreateReordersInput,
    CmdCreateReturnInput,
    CmdCreateSaleInput,
    CmdReceivePurchaseOrderInput,
)
from retail_agent.tools.queries import (
    QueryGetCustomerInput,
    QueryGetInventoryInput,
    QueryGetOrderInput,
    QueryListInput,
    QueryReportInput,
    QueryResolveInput,
    QueryResolvePeriodInput,
    QuerySearchProductsInput,
    QueryStockoutRiskInput,
    QueryTopProductsByMarginInput,
)


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def _decimal(value: str | Decimal | float | int) -> Decimal:
    return Decimal(str(value))


PROMOTION_SCOPE_CATEGORIES = frozenset({"apparel", "goods"})


def _ensure_strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object":
                node["additionalProperties"] = False
                properties = node.get("properties")
                if isinstance(properties, dict) and properties:
                    node["required"] = list(properties.keys())
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(schema)
    schema.pop("$schema", None)
    return schema


def pydantic_to_openai_tool(
    model: type[BaseModel],
    *,
    name: str,
    description: str,
) -> dict[str, Any]:
    schema = _ensure_strict_schema(model.model_json_schema())
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "strict": True,
            "parameters": schema,
        },
    }


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    name: str
    description: str
    input_model: type[BaseModel]
    is_command: bool
    handler: Callable[[BaseModel, SessionContext, str, str], dict[str, Any]]


class ToolRegistry:
    WRITE_TOOLS = frozenset(
        {
            "cmd_create_sale",
            "cmd_create_return",
            "cmd_create_promotion",
            "cmd_create_reorders",
            "cmd_receive_purchase_order",
        }
    )

    def __init__(
        self,
        *,
        create_sale: CreateSaleUseCase,
        create_return: CreateReturnUseCase,
        create_reorders: CreateReordersUseCase,
        receive_po: ReceivePurchaseOrderUseCase,
        create_promotion: CreatePromotionUseCase,
        search_products: SearchProductsUseCase,
        resolve_product_sku: ResolveProductSkuUseCase,
        run_report: RunReportUseCase,
        run_list: RunListUseCase,
        resolve_entity: ResolveEntityUseCase,
        top_margin: TopProductsByMarginUseCase,
        stockout_risk: StockoutRiskUseCase,
        uow_factory: UnitOfWorkFactory,
    ) -> None:
        self._create_sale = create_sale
        self._create_return = create_return
        self._create_reorders = create_reorders
        self._receive_po = receive_po
        self._create_promotion = create_promotion
        self._search_products = search_products
        self._resolve_product_sku = resolve_product_sku
        self._run_report = run_report
        self._run_list = run_list
        self._resolve_entity = resolve_entity
        self._top_margin = top_margin
        self._stockout_risk = stockout_risk
        self._uow_factory = uow_factory
        self._tools = self._build_tools()

    def _build_tools(self) -> dict[str, ToolDefinition]:
        tools = [
            ToolDefinition(
                name="cmd_create_sale",
                description=(
                    "Ring up a sale: decrement inventory and create an order. "
                    "Active promotions for order_date are applied automatically to unit_price. "
                    "Leave order_discount_pct at 0 when only item promotions apply."
                ),
                input_model=CmdCreateSaleInput,
                is_command=True,
                handler=self._handle_create_sale,
            ),
            ToolDefinition(
                name="cmd_create_return",
                description="Process a customer return with refund and optional restock.",
                input_model=CmdCreateReturnInput,
                is_command=True,
                handler=self._handle_create_return,
            ),
            ToolDefinition(
                name="cmd_create_promotion",
                description=(
                    "Create a percent-off promotion for a product or category. "
                    "Use scope_type='product' with scope_ref as product_id "
                    "(P-HOOD for hoodies, P-TEE for Classic Tee, P-TOTE, P-MUG, P-SOCK). "
                    "Use scope_type='category' with scope_ref 'apparel' or 'goods'."
                ),
                input_model=CmdCreatePromotionInput,
                is_command=True,
                handler=self._handle_create_promotion,
            ),
            ToolDefinition(
                name="cmd_create_reorders",
                description="Create purchase orders for products below reorder point.",
                input_model=CmdCreateReordersInput,
                is_command=True,
                handler=self._handle_create_reorders,
            ),
            ToolDefinition(
                name="cmd_receive_purchase_order",
                description="Receive units against an open purchase order and update inventory.",
                input_model=CmdReceivePurchaseOrderInput,
                is_command=True,
                handler=self._handle_receive_po,
            ),
            ToolDefinition(
                name="query_search_products",
                description="Search catalog variants by name, color, and size.",
                input_model=QuerySearchProductsInput,
                is_command=False,
                handler=self._handle_search_products,
            ),
            ToolDefinition(
                name="query_report",
                description=(
                    "Composable analytics report. Examples: top margin by product "
                    "(dataset=sales, group_by=product, metric=margin); customer spend "
                    "(group_by=customer, metric=revenue); orders by payment method "
                    "(metric=order_count); PO units by supplier "
                    "(dataset=purchase_orders, group_by=supplier, metric=units_ordered)."
                ),
                input_model=QueryReportInput,
                is_command=False,
                handler=self._handle_query_report,
            ),
            ToolDefinition(
                name="query_list",
                description=(
                    "List individual records. Examples: Sarah's orders "
                    "(entity=orders, customer_name=...); open POs "
                    "(entity=purchase_orders, status=open); returns on an order "
                    "(entity=returns, order_id=...)."
                ),
                input_model=QueryListInput,
                is_command=False,
                handler=self._handle_query_list,
            ),
            ToolDefinition(
                name="query_resolve",
                description=(
                    "Resolve a name to an id before writes or filtered queries. "
                    "Examples: customer name to customer_id; hoodie medium to SKU "
                    "(returns AMBIGUOUS_PRODUCT when multiple variants match)."
                ),
                input_model=QueryResolveInput,
                is_command=False,
                handler=self._handle_query_resolve,
            ),
            ToolDefinition(
                name="query_resolve_period",
                description=(
                    "Resolve relative period phrases to inclusive ISO dates. "
                    "Examples: last_month, this_month, last_30_days, ytd."
                ),
                input_model=QueryResolvePeriodInput,
                is_command=False,
                handler=self._handle_query_resolve_period,
            ),
            ToolDefinition(
                name="query_get_customer",
                description="Look up a customer ID by full name.",
                input_model=QueryGetCustomerInput,
                is_command=False,
                handler=self._handle_get_customer,
            ),
            ToolDefinition(
                name="query_get_order",
                description="Fetch an order header and line summary.",
                input_model=QueryGetOrderInput,
                is_command=False,
                handler=self._handle_get_order,
            ),
            ToolDefinition(
                name="query_get_inventory",
                description="Get on-hand quantity for a SKU.",
                input_model=QueryGetInventoryInput,
                is_command=False,
                handler=self._handle_get_inventory,
            ),
            ToolDefinition(
                name="query_top_products_by_margin",
                description="Rank products by profit margin over a date range.",
                input_model=QueryTopProductsByMarginInput,
                is_command=False,
                handler=self._handle_top_margin,
            ),
            ToolDefinition(
                name="query_stockout_risk",
                description="List products at risk of stocking out.",
                input_model=QueryStockoutRiskInput,
                is_command=False,
                handler=self._handle_stockout_risk,
            ),
        ]
        return {tool.name: tool for tool in tools}

    def list_openai_tools(self) -> list[dict[str, Any]]:
        return [
            pydantic_to_openai_tool(
                tool.input_model,
                name=tool.name,
                description=tool.description,
            )
            for tool in self._tools.values()
        ]

    def is_write_tool(self, name: str) -> bool:
        return name in self.WRITE_TOOLS

    def parse_arguments(self, name: str, arguments: str | dict[str, Any]) -> BaseModel:
        tool = self._tools[name]
        if isinstance(arguments, str):
            return tool.input_model.model_validate_json(arguments)
        return tool.input_model.model_validate(arguments)

    def execute(
        self,
        name: str,
        model: BaseModel,
        *,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        tool = self._tools[name]
        if tool.is_command:
            key = self._idempotency_key(turn_id, name, model)
            with self._uow_factory() as uow:
                cached = uow.idempotency.get_result(key)
            if cached is not None:
                return cached
            result = tool.handler(model, session, trace_id, turn_id)
            if result.get("ok"):
                with self._uow_factory() as uow:
                    uow.idempotency.store_result(
                        key,
                        command_type=name,
                        result=result,
                    )
            return result
        return tool.handler(model, session, trace_id, turn_id)

    @staticmethod
    def _idempotency_key(turn_id: str, name: str, model: BaseModel) -> str:
        payload = model.model_dump_json()
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
        return f"{turn_id}:{name}:{digest}"

    def execute_raw(
        self,
        name: str,
        arguments: str | dict[str, Any],
        *,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        try:
            model = self.parse_arguments(name, arguments)
        except ValidationError as exc:
            return {
                "ok": False,
                "error": {
                    "code": "INVALID_TOOL_ARGS",
                    "message": "Tool arguments failed schema validation.",
                    "details": {"issues": exc.errors()},
                },
            }
        return self.execute(
            name,
            model,
            session=session,
            trace_id=trace_id,
            turn_id=turn_id,
        )

    def _resolve_customer_id(
        self,
        customer_id: str | None,
        customer_name: str | None,
    ) -> str | None:
        if customer_id:
            return customer_id
        if not customer_name:
            return None
        with self._uow_factory() as uow:
            resolved = uow.customers.find_by_name(customer_name)
        if resolved is None:
            raise ProductNotFoundError(customer_name)
        return resolved

    def _resolve_sale_lines(self, model: CmdCreateSaleInput) -> tuple[SaleLineCommand, ...]:
        lines: list[SaleLineCommand] = []
        for line in model.items:
            sku = line.sku
            if not sku:
                if not line.product_name:
                    raise ProductNotFoundError("sale line missing sku and product_name")
                sku = self._resolve_product_sku.execute(
                    SearchProductsQuery(
                        product_name=line.product_name,
                        color=line.color,
                        size=line.size,
                    )
                )
            lines.append(SaleLineCommand(sku=sku, quantity=line.quantity))
        return tuple(lines)

    def _handle_create_sale(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, CmdCreateSaleInput)
        customer_id = self._resolve_customer_id(model.customer_id, model.customer_name)
        result = self._create_sale.execute(
            CreateSaleCommand(
                items=self._resolve_sale_lines(model),
                order_date=_parse_date(model.order_date),
                payment_method=model.payment_method,
                customer_id=customer_id,
                order_discount_pct=model.order_discount_pct,
                trace_id=trace_id,
                turn_id=turn_id,
            )
        )
        return {
            "ok": True,
            "data": {
                "order_id": result.order_id,
                "order_date": result.order_date.isoformat(),
                "customer_id": result.customer_id,
                "payment_method": result.payment_method,
                "total": str(result.total),
                "lines": [
                    {
                        "sku": line.sku,
                        "quantity": line.quantity,
                        "unit_price": str(line.unit_price),
                        "paid_unit_price": str(line.paid_unit_price),
                        "line_total": str(line.line_total),
                    }
                    for line in result.lines
                ],
            },
        }

    def _handle_create_return(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, CmdCreateReturnInput)
        order_id = session.resolve_order_id(model.order_id)
        if not order_id:
            raise ProductNotFoundError("last order")
        result = self._create_return.execute(
            CreateReturnCommand(
                order_id=order_id,
                sku=model.sku,
                quantity=model.quantity,
                condition=model.condition,
                return_date=_parse_date(model.return_date),
                trace_id=trace_id,
                turn_id=turn_id,
            )
        )
        return {
            "ok": True,
            "data": {
                "return_id": result.return_id,
                "order_id": result.order_id,
                "sku": result.sku,
                "quantity": result.quantity,
                "condition": result.condition,
                "refund_amount": str(result.refund_amount),
                "restocked": result.restocked,
            },
        }

    def _resolve_promotion_scope(
        self,
        scope_type: str,
        scope_ref: str,
    ) -> tuple[str, str]:
        """Map friendly product names (e.g. 'hoodie') to canonical product_id scope."""
        normalized = scope_ref.strip()
        with self._uow_factory() as uow:
            if scope_type == "product" and uow.products.list_skus_for_product(normalized):
                return scope_type, normalized
            if scope_type == "category" and normalized in PROMOTION_SCOPE_CATEGORIES:
                return scope_type, normalized

            matches = uow.products.search_variants(product_name=normalized)
            product_ids = sorted({variant.product_id for variant in matches})
            if len(product_ids) == 1:
                return "product", product_ids[0]
            if len(product_ids) > 1:
                raise AmbiguityError(product_ids)
        raise ProductNotFoundError(normalized)

    def _handle_create_promotion(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, CmdCreatePromotionInput)
        scope_type, scope_ref = self._resolve_promotion_scope(
            model.scope_type,
            model.scope_ref,
        )
        result = self._create_promotion.execute(
            CreatePromotionCommand(
                description=model.description,
                value=_decimal(model.value),
                scope_type=scope_type,
                scope_ref=scope_ref,
                start_date=_parse_date(model.start_date),
                end_date=_parse_date(model.end_date),
                promo_type=model.promo_type,
                trace_id=trace_id,
                turn_id=turn_id,
            )
        )
        return {
            "ok": True,
            "data": {
                "promo_id": result.promo_id,
                "description": result.description,
                "value": str(result.value),
                "scope_type": result.scope_type,
                "scope_ref": result.scope_ref,
                "start_date": result.start_date.isoformat(),
                "end_date": result.end_date.isoformat(),
            },
        }

    def _handle_create_reorders(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, CmdCreateReordersInput)
        result = self._create_reorders.execute(
            CreateReordersCommand(
                order_date=_parse_date(model.order_date),
                trace_id=trace_id,
                turn_id=turn_id,
            )
        )
        return {
            "ok": True,
            "data": {
                "purchase_orders": [
                    {
                        "po_id": po.po_id,
                        "supplier_id": po.supplier_id,
                        "product_id": po.product_id,
                        "product_name": po.product_name,
                        "qty_ordered": po.qty_ordered,
                        "unit_cost": str(po.unit_cost),
                    }
                    for po in result.purchase_orders
                ]
            },
        }

    def _handle_receive_po(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, CmdReceivePurchaseOrderInput)
        po_id = session.resolve_po_id(model.po_id)
        if not po_id:
            raise ProductNotFoundError("last purchase order")
        result = self._receive_po.execute(
            ReceivePurchaseOrderCommand(
                po_id=po_id,
                quantity_received=model.quantity_received,
                receive_date=_parse_date(model.receive_date),
                trace_id=trace_id,
                turn_id=turn_id,
            )
        )
        return {
            "ok": True,
            "data": {
                "po_id": result.po_id,
                "product_id": result.product_id,
                "sku": result.sku,
                "quantity_received": result.quantity_received,
                "qty_received_total": result.qty_received_total,
                "qty_ordered": result.qty_ordered,
                "status": result.status,
                "on_hand_after": result.on_hand_after,
            },
        }

    def _handle_search_products(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, QuerySearchProductsInput)
        result = self._search_products.execute(
            SearchProductsQuery(
                product_name=model.product_name,
                color=model.color,
                size=model.size,
            )
        )
        return {
            "ok": True,
            "data": {
                "matches": [
                    {
                        "sku": match.sku,
                        "product_id": match.product_id,
                        "product_name": match.product_name,
                        "color": match.color,
                        "size": match.size,
                    }
                    for match in result.matches
                ]
            },
        }

    def _handle_query_report(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, QueryReportInput)
        result = self._run_report.execute(
            RunReportQuery(
                dataset=model.dataset,
                group_by=model.group_by,
                metric=model.metric,
                period_start=_parse_date(model.period_start),
                period_end=_parse_date(model.period_end),
                limit=model.limit,
                sort=model.sort,
                filter_customer_id=model.filter_customer_id,
                filter_product_id=model.filter_product_id,
                filter_supplier_id=model.filter_supplier_id,
            )
        )
        return {
            "ok": True,
            "data": {
                "rows": [
                    {
                        "rank": row.rank,
                        "key": row.key,
                        "label": row.label,
                        "value": str(row.value),
                    }
                    for row in result.rows
                ]
            },
        }

    def _handle_query_list(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, QueryListInput)
        result = self._run_list.execute(
            RunListQuery(
                entity=model.entity,
                period_start=_parse_date(model.period_start) if model.period_start else None,
                period_end=_parse_date(model.period_end) if model.period_end else None,
                customer_id=model.customer_id,
                customer_name=model.customer_name,
                product_id=model.product_id,
                supplier_id=model.supplier_id,
                order_id=model.order_id,
                status=model.status,
                limit=model.limit,
            )
        )
        return {"ok": True, "data": {"rows": list(result.rows)}}

    def _handle_query_resolve(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, QueryResolveInput)
        try:
            result = self._resolve_entity.execute(
                ResolveEntityQuery(
                    entity_type=model.entity_type,
                    name=model.name,
                    color=model.color,
                    size=model.size,
                )
            )
        except AmbiguityError as exc:
            return {
                "ok": True,
                "data": {
                    "entity_type": model.entity_type,
                    "resolved": False,
                    "ambiguous": True,
                    "candidates": list(exc.candidates),
                },
            }
        return {
            "ok": True,
            "data": {
                "entity_type": result.entity_type,
                "resolved": result.resolved,
                "id": result.id,
                "label": result.label,
                "ambiguous": result.ambiguous,
                "candidates": list(result.candidates),
            },
        }

    def _handle_query_resolve_period(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, QueryResolvePeriodInput)
        start, end = resolve_period(model.phrase, reference_date=session.reference_date)
        return {
            "ok": True,
            "data": {
                "phrase": model.phrase,
                "period_start": start.isoformat(),
                "period_end": end.isoformat(),
            },
        }

    def _handle_get_customer(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, QueryGetCustomerInput)
        with self._uow_factory() as uow:
            customer_id = uow.customers.find_by_name(model.name)
        if customer_id is None:
            raise ProductNotFoundError(model.name)
        return {"ok": True, "data": {"customer_id": customer_id, "name": model.name}}

    def _handle_get_order(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, QueryGetOrderInput)
        order_id = session.resolve_order_id(model.order_id)
        if not order_id:
            raise ProductNotFoundError("last order")
        with self._uow_factory() as uow:
            order = uow.orders.get_order(order_id)
            if order is None:
                raise ProductNotFoundError(order_id)
            lines = uow.orders.list_lines(order_id)
        total = Decimal("0.00")
        line_payload = []
        for line in lines:
            paid = paid_unit_price(line.unit_price, line.order_discount_pct)
            line_total = round_half_up(paid * line.quantity)
            total += line_total
            line_payload.append(
                {
                    "sku": line.sku,
                    "quantity": line.quantity,
                    "unit_price": str(line.unit_price),
                    "paid_unit_price": str(paid),
                    "line_total": str(line_total),
                }
            )
        return {
            "ok": True,
            "data": {
                "order_id": order.order_id,
                "order_date": order.order_date.isoformat(),
                "customer_id": order.customer_id,
                "payment_method": order.payment_method,
                "order_discount_pct": order.order_discount_pct,
                "total": str(total),
                "lines": line_payload,
            },
        }

    def _handle_get_inventory(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, QueryGetInventoryInput)
        with self._uow_factory() as uow:
            on_hand = uow.inventory.get_on_hand(model.sku)
        return {"ok": True, "data": {"sku": model.sku, "on_hand_qty": on_hand}}

    def _handle_top_margin(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, QueryTopProductsByMarginInput)
        result = self._top_margin.execute(
            TopProductsByMarginQuery(
                period_start=_parse_date(model.period_start),
                period_end=_parse_date(model.period_end),
                limit=model.limit,
            )
        )
        return {
            "ok": True,
            "data": {
                "products": [
                    {
                        "rank": row.rank,
                        "product_id": row.product_id,
                        "product_name": row.product_name,
                        "revenue": str(row.revenue),
                        "cogs": str(row.cogs),
                        "margin": str(row.margin),
                    }
                    for row in result.products
                ]
            },
        }

    def _handle_stockout_risk(
        self,
        model: BaseModel,
        session: SessionContext,
        trace_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        assert isinstance(model, QueryStockoutRiskInput)
        result = self._stockout_risk.execute(
            StockoutRiskQuery(
                velocity_start=_parse_date(model.velocity_start),
                velocity_end=_parse_date(model.velocity_end),
                min_days_of_cover=model.min_days_of_cover,
            )
        )
        return {
            "ok": True,
            "data": {
                "products": [
                    {
                        "product_id": row.product_id,
                        "product_name": row.product_name,
                        "total_on_hand": row.total_on_hand,
                        "reorder_point": row.reorder_point,
                        "units_sold_window": row.units_sold_window,
                        "days_of_cover": (
                            str(row.days_of_cover)
                            if row.days_of_cover is not None
                            else None
                        ),
                    }
                    for row in result.products
                ]
            },
        }
