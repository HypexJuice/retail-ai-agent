from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import uuid4

from retail_agent.domain.events import PurchaseOrderCreated
from retail_agent.domain.policies import SupplierOffer, select_supplier
from retail_agent.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory


@dataclass(frozen=True, slots=True)
class CreateReordersCommand:
    order_date: date
    trace_id: str | None = None
    turn_id: str | None = None


@dataclass(frozen=True, slots=True)
class PurchaseOrderSummary:
    po_id: str
    supplier_id: str
    product_id: str
    product_name: str
    qty_ordered: int
    unit_cost: Decimal


@dataclass(frozen=True, slots=True)
class CreateReordersResult:
    purchase_orders: tuple[PurchaseOrderSummary, ...]


class CreateReordersUseCase:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, command: CreateReordersCommand) -> CreateReordersResult:
        trace_id = command.trace_id or str(uuid4())
        with self._uow_factory() as uow:
            return self._execute(command, uow, trace_id)

    def _execute(
        self,
        command: CreateReordersCommand,
        uow: UnitOfWork,
        trace_id: str,
    ) -> CreateReordersResult:
        below_reorder = uow.inventory.list_below_reorder_point()
        grouped: dict[str, list] = {}
        for snapshot in below_reorder:
            grouped.setdefault(snapshot.product_id, []).append(snapshot)

        created: list[PurchaseOrderSummary] = []
        for product_id, snapshots in sorted(grouped.items()):
            qty_ordered = sum(snapshot.reorder_qty for snapshot in snapshots)
            product_name = snapshots[0].product_name

            catalog = uow.suppliers.list_catalog_for_product(product_id)
            offers = [
                SupplierOffer(
                    supplier_id=entry.supplier_id,
                    product_id=entry.product_id,
                    unit_cost=entry.unit_cost,
                    lead_time_days=entry.lead_time_days,
                )
                for entry in catalog
            ]
            supplier = select_supplier(offers)

            po_id = uow.purchase_orders.next_po_id()
            uow.purchase_orders.create(
                po_id=po_id,
                supplier_id=supplier.supplier_id,
                product_id=product_id,
                qty_ordered=qty_ordered,
                order_date=command.order_date,
            )
            uow.events.append_purchase_order_created(
                PurchaseOrderCreated(
                    po_id=po_id,
                    supplier_id=supplier.supplier_id,
                    product_id=product_id,
                    qty_ordered=qty_ordered,
                    unit_cost=supplier.unit_cost,
                    order_date=command.order_date,
                ),
                trace_id=trace_id,
                turn_id=command.turn_id,
            )
            created.append(
                PurchaseOrderSummary(
                    po_id=po_id,
                    supplier_id=supplier.supplier_id,
                    product_id=product_id,
                    product_name=product_name,
                    qty_ordered=qty_ordered,
                    unit_cost=supplier.unit_cost,
                )
            )

        return CreateReordersResult(purchase_orders=tuple(created))
