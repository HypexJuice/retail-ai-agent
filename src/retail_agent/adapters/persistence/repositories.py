from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from retail_agent.adapters.persistence.mappers import (
    product_ref_from_row,
    promotion_from_model,
    sale_created_to_payload,
)
from retail_agent.adapters.persistence.models import (
    Customer,
    DomainEvent,
    IdempotencyKey,
    InventoryLevel,
    Order,
    OrderLine,
    PaymentMethod,
    Product,
    ProductVariant,
    Promotion as PromotionModel,
    PromotionScopeType as OrmPromotionScopeType,
    PromotionType as OrmPromotionType,
    PurchaseOrder,
    PurchaseOrderStatus,
    Return,
    ReturnCondition,
    Supplier,
    SupplierCatalogEntry,
)
from retail_agent.domain.analytics import (
    OrderLineFact,
    ProductVelocityFact,
    PurchaseOrderFact,
    ReturnFact,
)
from retail_agent.domain.catalog import normalize_size
from retail_agent.domain.events import (
    PromotionCreated,
    PurchaseOrderCreated,
    PurchaseOrderReceived,
    ReturnProcessed,
    SaleCreated,
)
from retail_agent.domain.pricing import ProductRef, Promotion, paid_unit_price, round_half_up
from retail_agent.ports.unit_of_work import (
    InventorySnapshot,
    OrderHeader,
    OrderLineRecord,
    OrderLineSummary,
    OrderSummary,
    ProductVariantInfo,
    PurchaseOrderRecord,
    PurchaseOrderSummary,
    ReturnRecord,
    SupplierCatalogRecord,
)


def _variant_info(variant: ProductVariant, product: Product) -> ProductVariantInfo:
    return ProductVariantInfo(
        sku=variant.sku,
        product_id=product.product_id,
        product_name=product.product_name,
        category=product.category,
        color=variant.color,
        size=variant.size,
        retail_price=product.retail_price,
    )


def _inventory_snapshot(inventory: InventoryLevel, variant: ProductVariant, product: Product) -> InventorySnapshot:
    return InventorySnapshot(
        sku=inventory.sku,
        product_id=product.product_id,
        product_name=product.product_name,
        on_hand_qty=inventory.on_hand_qty,
        reorder_point=inventory.reorder_point,
        reorder_qty=inventory.reorder_qty,
    )


def _po_record(model: PurchaseOrder) -> PurchaseOrderRecord:
    return PurchaseOrderRecord(
        po_id=model.po_id,
        supplier_id=model.supplier_id,
        product_id=model.product_id,
        qty_ordered=model.qty_ordered,
        qty_received=model.qty_received,
        status=model.status.value,
        order_date=model.order_date,
    )


class SqlAlchemyProductRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_product_ref(self, sku: str) -> ProductRef | None:
        variant = self.get_variant(sku)
        if variant is None:
            return None
        return product_ref_from_row(
            product_id=variant.product_id,
            category=variant.category,
            retail_price=variant.retail_price,
        )

    def get_variant(self, sku: str) -> ProductVariantInfo | None:
        stmt = (
            select(ProductVariant, Product)
            .join(Product, ProductVariant.product_id == Product.product_id)
            .where(ProductVariant.sku == sku)
        )
        row = self._session.execute(stmt).one_or_none()
        if row is None:
            return None
        variant, product = row
        return _variant_info(variant, product)

    def search_variants(
        self,
        *,
        product_name: str | None = None,
        color: str | None = None,
        size: str | None = None,
    ) -> list[ProductVariantInfo]:
        stmt = select(ProductVariant, Product).join(
            Product, ProductVariant.product_id == Product.product_id
        )
        if product_name:
            stmt = stmt.where(Product.product_name.ilike(f"%{product_name}%"))
        if color:
            stmt = stmt.where(ProductVariant.color.ilike(color))
        normalized_size = normalize_size(size)
        if normalized_size:
            stmt = stmt.where(ProductVariant.size == normalized_size)
        rows = self._session.execute(stmt.order_by(ProductVariant.sku)).all()
        return [_variant_info(variant, product) for variant, product in rows]

    def list_skus_for_product(self, product_id: str) -> list[str]:
        stmt = (
            select(ProductVariant.sku)
            .where(ProductVariant.product_id == product_id)
            .order_by(ProductVariant.sku)
        )
        return list(self._session.scalars(stmt).all())


class SqlAlchemyCustomerRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def find_by_name(self, name: str) -> str | None:
        stmt = select(Customer.customer_id).where(Customer.name.ilike(name))
        return self._session.scalar(stmt)

    def get_name(self, customer_id: str) -> str | None:
        stmt = select(Customer.name).where(Customer.customer_id == customer_id)
        return self._session.scalar(stmt)


class SqlAlchemyPromotionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_date(self, sale_date: date) -> list[Promotion]:
        stmt = select(PromotionModel).where(
            PromotionModel.start_date <= sale_date,
            PromotionModel.end_date >= sale_date,
        )
        models = self._session.scalars(stmt).all()
        return [promotion_from_model(model) for model in models]

    def next_promo_id(self) -> str:
        max_promo_id = self._session.scalar(select(func.max(PromotionModel.promo_id)))
        if max_promo_id is None:
            return "PR-001"
        sequence = int(max_promo_id.split("-", 1)[1])
        return f"PR-{sequence + 1:03d}"

    def create(
        self,
        *,
        promo_id: str,
        description: str,
        promo_type: str,
        value: Decimal,
        scope_type: str,
        scope_ref: str,
        start_date: date,
        end_date: date,
    ) -> None:
        self._session.add(
            PromotionModel(
                promo_id=promo_id,
                description=description,
                type=OrmPromotionType(promo_type),
                value=value,
                scope_type=OrmPromotionScopeType(scope_type),
                scope_ref=scope_ref,
                start_date=start_date,
                end_date=end_date,
            )
        )


class SqlAlchemyInventoryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_and_get(self, sku: str) -> int:
        stmt = (
            select(InventoryLevel)
            .where(InventoryLevel.sku == sku)
            .with_for_update()
        )
        inventory = self._session.scalar(stmt)
        if inventory is None:
            raise LookupError(f"Inventory row not found for sku {sku}")
        return inventory.on_hand_qty

    def get_on_hand(self, sku: str) -> int:
        qty = self._session.scalar(
            select(InventoryLevel.on_hand_qty).where(InventoryLevel.sku == sku)
        )
        if qty is None:
            raise LookupError(f"Inventory row not found for sku {sku}")
        return qty

    def decrement(self, sku: str, quantity: int) -> None:
        inventory = self._session.get(InventoryLevel, sku, with_for_update=True)
        if inventory is None:
            raise LookupError(f"Inventory row not found for sku {sku}")
        inventory.on_hand_qty -= quantity

    def increment(self, sku: str, quantity: int) -> None:
        inventory = self._session.get(InventoryLevel, sku, with_for_update=True)
        if inventory is None:
            raise LookupError(f"Inventory row not found for sku {sku}")
        inventory.on_hand_qty += quantity

    def list_all(self) -> list[InventorySnapshot]:
        stmt = (
            select(InventoryLevel, ProductVariant, Product)
            .join(ProductVariant, InventoryLevel.sku == ProductVariant.sku)
            .join(Product, ProductVariant.product_id == Product.product_id)
            .order_by(InventoryLevel.sku)
        )
        rows = self._session.execute(stmt).all()
        return [_inventory_snapshot(inv, variant, product) for inv, variant, product in rows]

    def list_below_reorder_point(self) -> list[InventorySnapshot]:
        return [
            snapshot
            for snapshot in self.list_all()
            if snapshot.on_hand_qty <= snapshot.reorder_point
        ]


class SqlAlchemyOrderRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def next_order_id(self) -> str:
        max_order_id = self._session.scalar(select(func.max(Order.order_id)))
        if max_order_id is None:
            return "O-1001"
        sequence = int(max_order_id.split("-", 1)[1])
        return f"O-{sequence + 1}"

    def get_order(self, order_id: str) -> OrderHeader | None:
        order = self._session.get(Order, order_id)
        if order is None:
            return None
        return OrderHeader(
            order_id=order.order_id,
            order_date=order.order_date,
            customer_id=order.customer_id,
            order_discount_pct=order.order_discount_pct,
            payment_method=order.payment_method.value,
        )

    def get_line(self, order_id: str, sku: str) -> OrderLineRecord | None:
        stmt = (
            select(OrderLine, Order, ProductVariant, Product)
            .join(Order, OrderLine.order_id == Order.order_id)
            .join(ProductVariant, OrderLine.sku == ProductVariant.sku)
            .join(Product, ProductVariant.product_id == Product.product_id)
            .where(OrderLine.order_id == order_id, OrderLine.sku == sku)
        )
        row = self._session.execute(stmt).one_or_none()
        if row is None:
            return None
        line, order, _variant, product = row
        return OrderLineRecord(
            order_id=line.order_id,
            line_no=line.line_no,
            sku=line.sku,
            product_id=product.product_id,
            product_name=product.product_name,
            quantity=line.quantity,
            unit_price=line.unit_price,
            order_date=order.order_date,
            order_discount_pct=order.order_discount_pct,
        )

    def list_lines(self, order_id: str) -> list[OrderLineRecord]:
        stmt = (
            select(OrderLine, Order, ProductVariant, Product)
            .join(Order, OrderLine.order_id == Order.order_id)
            .join(ProductVariant, OrderLine.sku == ProductVariant.sku)
            .join(Product, ProductVariant.product_id == Product.product_id)
            .where(OrderLine.order_id == order_id)
            .order_by(OrderLine.line_no)
        )
        rows = self._session.execute(stmt).all()
        return [
            OrderLineRecord(
                order_id=line.order_id,
                line_no=line.line_no,
                sku=line.sku,
                product_id=product.product_id,
                product_name=product.product_name,
                quantity=line.quantity,
                unit_price=line.unit_price,
                order_date=order.order_date,
                order_discount_pct=order.order_discount_pct,
            )
            for line, order, _variant, product in rows
        ]

    def create(
        self,
        *,
        order_id: str,
        order_date: date,
        customer_id: str | None,
        order_discount_pct: int,
        payment_method: str,
        lines: list[tuple[str, int, Decimal]],
    ) -> None:
        order = Order(
            order_id=order_id,
            order_date=order_date,
            customer_id=customer_id,
            order_discount_pct=order_discount_pct,
            payment_method=PaymentMethod(payment_method),
        )
        self._session.add(order)
        for line_no, (sku, quantity, unit_price) in enumerate(lines, start=1):
            self._session.add(
                OrderLine(
                    order_id=order_id,
                    line_no=line_no,
                    sku=sku,
                    quantity=quantity,
                    unit_price=unit_price,
                )
            )

    def list_lines_in_period(self, start: date, end: date) -> list[OrderLineFact]:
        stmt = (
            select(OrderLine, Order, ProductVariant, Product)
            .join(Order, OrderLine.order_id == Order.order_id)
            .join(ProductVariant, OrderLine.sku == ProductVariant.sku)
            .join(Product, ProductVariant.product_id == Product.product_id)
            .where(Order.order_date >= start, Order.order_date <= end)
        )
        rows = self._session.execute(stmt).all()
        return [
            OrderLineFact(
                sku=line.sku,
                product_id=product.product_id,
                product_name=product.product_name,
                quantity=line.quantity,
                unit_price=line.unit_price,
                order_discount_pct=order.order_discount_pct,
                order_date=order.order_date,
                order_id=order.order_id,
                customer_id=order.customer_id,
                category=product.category,
                payment_method=order.payment_method.value,
            )
            for line, order, _variant, product in rows
        ]

    def list_order_summaries(
        self,
        *,
        start: date | None = None,
        end: date | None = None,
        customer_id: str | None = None,
        order_id: str | None = None,
        limit: int = 20,
    ) -> list[OrderSummary]:
        stmt = (
            select(Order, Customer.name)
            .outerjoin(Customer, Order.customer_id == Customer.customer_id)
            .order_by(Order.order_date.desc(), Order.order_id.desc())
        )
        if start is not None:
            stmt = stmt.where(Order.order_date >= start)
        if end is not None:
            stmt = stmt.where(Order.order_date <= end)
        if customer_id is not None:
            stmt = stmt.where(Order.customer_id == customer_id)
        if order_id is not None:
            stmt = stmt.where(Order.order_id == order_id)
        stmt = stmt.limit(limit)
        rows = self._session.execute(stmt).all()
        summaries: list[OrderSummary] = []
        for order, customer_name in rows:
            lines = self.list_lines(order.order_id)
            total = Decimal("0.00")
            for line in lines:
                paid = paid_unit_price(line.unit_price, line.order_discount_pct)
                total += round_half_up(paid * line.quantity)
            summaries.append(
                OrderSummary(
                    order_id=order.order_id,
                    order_date=order.order_date,
                    customer_id=order.customer_id,
                    customer_name=customer_name,
                    payment_method=order.payment_method.value,
                    total=total,
                )
            )
        return summaries

    def list_line_summaries(
        self,
        *,
        start: date | None = None,
        end: date | None = None,
        customer_id: str | None = None,
        product_id: str | None = None,
        order_id: str | None = None,
        limit: int = 20,
    ) -> list[OrderLineSummary]:
        stmt = (
            select(OrderLine, Order, ProductVariant, Product)
            .join(Order, OrderLine.order_id == Order.order_id)
            .join(ProductVariant, OrderLine.sku == ProductVariant.sku)
            .join(Product, ProductVariant.product_id == Product.product_id)
            .order_by(Order.order_date.desc(), Order.order_id.desc(), OrderLine.line_no)
        )
        if start is not None:
            stmt = stmt.where(Order.order_date >= start)
        if end is not None:
            stmt = stmt.where(Order.order_date <= end)
        if customer_id is not None:
            stmt = stmt.where(Order.customer_id == customer_id)
        if product_id is not None:
            stmt = stmt.where(Product.product_id == product_id)
        if order_id is not None:
            stmt = stmt.where(Order.order_id == order_id)
        stmt = stmt.limit(limit)
        rows = self._session.execute(stmt).all()
        return [
            OrderLineSummary(
                order_id=line.order_id,
                order_date=order.order_date,
                sku=line.sku,
                product_id=product.product_id,
                product_name=product.product_name,
                quantity=line.quantity,
                line_total=round_half_up(
                    paid_unit_price(line.unit_price, order.order_discount_pct) * line.quantity
                ),
                customer_id=order.customer_id,
            )
            for line, order, _variant, product in rows
        ]


class SqlAlchemyReturnRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def next_return_id(self) -> str:
        max_return_id = self._session.scalar(select(func.max(Return.return_id)))
        if max_return_id is None:
            return "R-2001"
        sequence = int(max_return_id.split("-", 1)[1])
        return f"R-{sequence + 1}"

    def sum_returned_quantity(self, order_id: str, sku: str) -> int:
        stmt = select(func.coalesce(func.sum(Return.quantity), 0)).where(
            Return.order_id == order_id,
            Return.sku == sku,
        )
        return int(self._session.scalar(stmt))

    def create(
        self,
        *,
        return_id: str,
        return_date: date,
        order_id: str,
        sku: str,
        quantity: int,
        condition: str,
        refund_amount: Decimal,
    ) -> None:
        self._session.add(
            Return(
                return_id=return_id,
                return_date=return_date,
                order_id=order_id,
                sku=sku,
                quantity=quantity,
                condition=ReturnCondition(condition),
                refund_amount=refund_amount,
            )
        )

    def list_in_period(self, start: date, end: date) -> list[ReturnFact]:
        stmt = (
            select(Return, ProductVariant, Product, Order)
            .join(ProductVariant, Return.sku == ProductVariant.sku)
            .join(Product, ProductVariant.product_id == Product.product_id)
            .join(Order, Return.order_id == Order.order_id)
            .where(Return.return_date >= start, Return.return_date <= end)
        )
        rows = self._session.execute(stmt).all()
        return [
            ReturnFact(
                sku=ret.sku,
                product_id=product.product_id,
                quantity=ret.quantity,
                condition=ret.condition.value,
                refund_amount=ret.refund_amount,
                return_date=ret.return_date,
                order_id=ret.order_id,
                customer_id=order.customer_id,
                product_name=product.product_name,
            )
            for ret, _variant, product, order in rows
        ]

    def list_return_records(
        self,
        *,
        start: date | None = None,
        end: date | None = None,
        order_id: str | None = None,
        customer_id: str | None = None,
        limit: int = 20,
    ) -> list[ReturnRecord]:
        stmt = (
            select(Return, ProductVariant, Product, Order)
            .join(ProductVariant, Return.sku == ProductVariant.sku)
            .join(Product, ProductVariant.product_id == Product.product_id)
            .join(Order, Return.order_id == Order.order_id)
            .order_by(Return.return_date.desc(), Return.return_id.desc())
        )
        if start is not None:
            stmt = stmt.where(Return.return_date >= start)
        if end is not None:
            stmt = stmt.where(Return.return_date <= end)
        if order_id is not None:
            stmt = stmt.where(Return.order_id == order_id)
        if customer_id is not None:
            stmt = stmt.where(Order.customer_id == customer_id)
        stmt = stmt.limit(limit)
        rows = self._session.execute(stmt).all()
        return [
            ReturnRecord(
                return_id=ret.return_id,
                return_date=ret.return_date,
                order_id=ret.order_id,
                sku=ret.sku,
                product_id=product.product_id,
                product_name=product.product_name,
                quantity=ret.quantity,
                condition=ret.condition.value,
                refund_amount=ret.refund_amount,
                customer_id=order.customer_id,
            )
            for ret, _variant, product, order in rows
        ]


class SqlAlchemySupplierRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_catalog_for_product(self, product_id: str) -> list[SupplierCatalogRecord]:
        stmt = select(SupplierCatalogEntry).where(
            SupplierCatalogEntry.product_id == product_id
        )
        entries = self._session.scalars(stmt).all()
        return [
            SupplierCatalogRecord(
                supplier_id=entry.supplier_id,
                product_id=entry.product_id,
                unit_cost=entry.unit_cost,
                lead_time_days=entry.lead_time_days,
            )
            for entry in entries
        ]

    def find_by_name(self, name: str) -> str | None:
        stmt = select(Supplier.supplier_id).where(Supplier.supplier_name.ilike(name))
        return self._session.scalar(stmt)

    def get_name(self, supplier_id: str) -> str | None:
        stmt = select(Supplier.supplier_name).where(Supplier.supplier_id == supplier_id)
        return self._session.scalar(stmt)


class SqlAlchemyPurchaseOrderRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def next_po_id(self) -> str:
        max_po_id = self._session.scalar(select(func.max(PurchaseOrder.po_id)))
        if max_po_id is None:
            return "PO-1001"
        sequence = int(max_po_id.split("-", 1)[1])
        return f"PO-{sequence + 1}"

    def create(
        self,
        *,
        po_id: str,
        supplier_id: str,
        product_id: str,
        qty_ordered: int,
        order_date: date,
    ) -> None:
        self._session.add(
            PurchaseOrder(
                po_id=po_id,
                supplier_id=supplier_id,
                product_id=product_id,
                qty_ordered=qty_ordered,
                qty_received=0,
                status=PurchaseOrderStatus.OPEN,
                order_date=order_date,
            )
        )

    def lock_and_get(self, po_id: str) -> PurchaseOrderRecord:
        stmt = select(PurchaseOrder).where(PurchaseOrder.po_id == po_id).with_for_update()
        model = self._session.scalar(stmt)
        if model is None:
            raise LookupError(f"Purchase order not found: {po_id}")
        return _po_record(model)

    def receive(self, po_id: str, quantity: int) -> PurchaseOrderRecord:
        model = self._session.scalar(
            select(PurchaseOrder).where(PurchaseOrder.po_id == po_id).with_for_update()
        )
        if model is None:
            raise LookupError(f"Purchase order not found: {po_id}")
        remaining = model.qty_ordered - model.qty_received
        if quantity > remaining:
            raise ValueError(
                f"Cannot receive {quantity} units; only {remaining} remaining on {po_id}"
            )
        model.qty_received += quantity
        if model.qty_received >= model.qty_ordered:
            model.status = PurchaseOrderStatus.CLOSED
        return _po_record(model)

    def list_in_period(self, start: date, end: date) -> list[PurchaseOrderFact]:
        stmt = (
            select(PurchaseOrder, Product.product_name, SupplierCatalogEntry.unit_cost)
            .join(Product, PurchaseOrder.product_id == Product.product_id)
            .join(
                SupplierCatalogEntry,
                (SupplierCatalogEntry.supplier_id == PurchaseOrder.supplier_id)
                & (SupplierCatalogEntry.product_id == PurchaseOrder.product_id),
            )
            .where(PurchaseOrder.order_date >= start, PurchaseOrder.order_date <= end)
        )
        rows = self._session.execute(stmt).all()
        return [
            PurchaseOrderFact(
                po_id=po.po_id,
                supplier_id=po.supplier_id,
                product_id=po.product_id,
                product_name=product_name,
                qty_ordered=po.qty_ordered,
                unit_cost=unit_cost,
                order_date=po.order_date,
            )
            for po, product_name, unit_cost in rows
        ]

    def list_summaries(
        self,
        *,
        start: date | None = None,
        end: date | None = None,
        supplier_id: str | None = None,
        status: str | None = None,
        limit: int = 20,
    ) -> list[PurchaseOrderSummary]:
        stmt = (
            select(PurchaseOrder, Product.product_name, Supplier.supplier_name)
            .join(Product, PurchaseOrder.product_id == Product.product_id)
            .join(Supplier, PurchaseOrder.supplier_id == Supplier.supplier_id)
            .order_by(PurchaseOrder.order_date.desc(), PurchaseOrder.po_id.desc())
        )
        if start is not None:
            stmt = stmt.where(PurchaseOrder.order_date >= start)
        if end is not None:
            stmt = stmt.where(PurchaseOrder.order_date <= end)
        if supplier_id is not None:
            stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
        if status is not None:
            stmt = stmt.where(PurchaseOrder.status == PurchaseOrderStatus(status))
        stmt = stmt.limit(limit)
        rows = self._session.execute(stmt).all()
        return [
            PurchaseOrderSummary(
                po_id=po.po_id,
                supplier_id=po.supplier_id,
                supplier_name=supplier_name,
                product_id=po.product_id,
                product_name=product_name,
                qty_ordered=po.qty_ordered,
                qty_received=po.qty_received,
                status=po.status.value,
                order_date=po.order_date,
            )
            for po, product_name, supplier_name in rows
        ]


class SqlAlchemyAnalyticsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_sales_velocity(self, start: date, end: date) -> list[ProductVelocityFact]:
        stmt = (
            select(
                Product.product_id,
                Product.product_name,
                func.sum(OrderLine.quantity).label("units_sold"),
            )
            .select_from(OrderLine)
            .join(Order, OrderLine.order_id == Order.order_id)
            .join(ProductVariant, OrderLine.sku == ProductVariant.sku)
            .join(Product, ProductVariant.product_id == Product.product_id)
            .where(Order.order_date >= start, Order.order_date <= end)
            .group_by(Product.product_id, Product.product_name)
        )
        rows = self._session.execute(stmt).all()
        return [
            ProductVelocityFact(
                product_id=product_id,
                product_name=product_name,
                units_sold=int(units_sold),
            )
            for product_id, product_name, units_sold in rows
        ]


class SqlAlchemyIdempotencyRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_result(self, key: str) -> dict | None:
        model = self._session.get(IdempotencyKey, key)
        if model is None:
            return None
        return dict(model.result)

    def store_result(self, key: str, *, command_type: str, result: dict) -> None:
        existing = self._session.get(IdempotencyKey, key)
        if existing is not None:
            return
        self._session.add(
            IdempotencyKey(
                key=key,
                command_type=command_type,
                result=result,
            )
        )


class SqlAlchemyEventRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _append(
        self,
        *,
        trace_id: str,
        aggregate_type: str,
        aggregate_id: str,
        event_type: str,
        payload: dict,
        turn_id: str | None = None,
    ) -> None:
        self._session.add(
            DomainEvent(
                trace_id=trace_id,
                turn_id=turn_id,
                aggregate_type=aggregate_type,
                aggregate_id=aggregate_id,
                event_type=event_type,
                payload=payload,
            )
        )

    def append_sale_created(
        self,
        event: SaleCreated,
        *,
        trace_id: str,
        turn_id: str | None = None,
    ) -> None:
        self._append(
            trace_id=trace_id,
            turn_id=turn_id,
            aggregate_type="Order",
            aggregate_id=event.order_id,
            event_type="SaleCreated",
            payload=sale_created_to_payload(event),
        )

    def append_return_processed(
        self,
        event: ReturnProcessed,
        *,
        trace_id: str,
        turn_id: str | None = None,
    ) -> None:
        self._append(
            trace_id=trace_id,
            turn_id=turn_id,
            aggregate_type="Return",
            aggregate_id=event.return_id,
            event_type="ReturnProcessed",
            payload={
                "return_id": event.return_id,
                "order_id": event.order_id,
                "sku": event.sku,
                "quantity": event.quantity,
                "condition": event.condition,
                "refund_amount": str(event.refund_amount),
                "restocked": event.restocked,
            },
        )

    def append_purchase_order_created(
        self,
        event: PurchaseOrderCreated,
        *,
        trace_id: str,
        turn_id: str | None = None,
    ) -> None:
        self._append(
            trace_id=trace_id,
            turn_id=turn_id,
            aggregate_type="PurchaseOrder",
            aggregate_id=event.po_id,
            event_type="PurchaseOrderCreated",
            payload={
                "po_id": event.po_id,
                "supplier_id": event.supplier_id,
                "product_id": event.product_id,
                "qty_ordered": event.qty_ordered,
                "unit_cost": str(event.unit_cost),
                "order_date": event.order_date.isoformat(),
            },
        )

    def append_purchase_order_received(
        self,
        event: PurchaseOrderReceived,
        *,
        trace_id: str,
        turn_id: str | None = None,
    ) -> None:
        self._append(
            trace_id=trace_id,
            turn_id=turn_id,
            aggregate_type="PurchaseOrder",
            aggregate_id=event.po_id,
            event_type="PurchaseOrderReceived",
            payload={
                "po_id": event.po_id,
                "product_id": event.product_id,
                "quantity_received": event.quantity_received,
                "qty_received_total": event.qty_received_total,
                "qty_ordered": event.qty_ordered,
                "status": event.status,
                "receive_date": event.receive_date.isoformat(),
            },
        )

    def append_promotion_created(
        self,
        event: PromotionCreated,
        *,
        trace_id: str,
        turn_id: str | None = None,
    ) -> None:
        self._append(
            trace_id=trace_id,
            turn_id=turn_id,
            aggregate_type="Promotion",
            aggregate_id=event.promo_id,
            event_type="PromotionCreated",
            payload={
                "promo_id": event.promo_id,
                "description": event.description,
                "scope_type": event.scope_type,
                "scope_ref": event.scope_ref,
                "value": str(event.value),
                "start_date": event.start_date.isoformat(),
                "end_date": event.end_date.isoformat(),
            },
        )
