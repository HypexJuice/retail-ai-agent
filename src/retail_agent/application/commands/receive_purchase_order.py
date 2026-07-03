from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from uuid import uuid4

from retail_agent.domain.events import PurchaseOrderReceived
from retail_agent.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory


@dataclass(frozen=True, slots=True)
class ReceivePurchaseOrderCommand:
    po_id: str
    quantity_received: int
    receive_date: date
    trace_id: str | None = None
    turn_id: str | None = None


@dataclass(frozen=True, slots=True)
class ReceivePurchaseOrderResult:
    po_id: str
    product_id: str
    quantity_received: int
    qty_received_total: int
    qty_ordered: int
    status: str
    sku: str
    on_hand_after: int


class ReceivePurchaseOrderUseCase:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, command: ReceivePurchaseOrderCommand) -> ReceivePurchaseOrderResult:
        trace_id = command.trace_id or str(uuid4())
        with self._uow_factory() as uow:
            return self._execute(command, uow, trace_id)

    def _execute(
        self,
        command: ReceivePurchaseOrderCommand,
        uow: UnitOfWork,
        trace_id: str,
    ) -> ReceivePurchaseOrderResult:
        uow.purchase_orders.lock_and_get(command.po_id)
        updated = uow.purchase_orders.receive(command.po_id, command.quantity_received)

        skus = uow.products.list_skus_for_product(updated.product_id)
        if len(skus) != 1:
            raise ValueError(
                f"Receive not supported for multi-SKU product {updated.product_id}"
            )
        sku = skus[0]

        uow.inventory.lock_and_get(sku)
        uow.inventory.increment(sku, command.quantity_received)
        on_hand_after = uow.inventory.get_on_hand(sku)

        uow.events.append_purchase_order_received(
            PurchaseOrderReceived(
                po_id=updated.po_id,
                product_id=updated.product_id,
                quantity_received=command.quantity_received,
                qty_received_total=updated.qty_received,
                qty_ordered=updated.qty_ordered,
                status=updated.status,
                receive_date=command.receive_date,
            ),
            trace_id=trace_id,
            turn_id=command.turn_id,
        )

        return ReceivePurchaseOrderResult(
            po_id=updated.po_id,
            product_id=updated.product_id,
            quantity_received=command.quantity_received,
            qty_received_total=updated.qty_received,
            qty_ordered=updated.qty_ordered,
            status=updated.status,
            sku=sku,
            on_hand_after=on_hand_after,
        )
