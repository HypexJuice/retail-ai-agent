from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy.orm import Session

from retail_agent.adapters.persistence.repositories import (
    SqlAlchemyAnalyticsRepository,
    SqlAlchemyCustomerRepository,
    SqlAlchemyEventRepository,
    SqlAlchemyIdempotencyRepository,
    SqlAlchemyInventoryRepository,
    SqlAlchemyOrderRepository,
    SqlAlchemyProductRepository,
    SqlAlchemyPromotionRepository,
    SqlAlchemyPurchaseOrderRepository,
    SqlAlchemyReturnRepository,
    SqlAlchemySupplierRepository,
)
from retail_agent.ports.unit_of_work import UnitOfWork


class SqlAlchemyUnitOfWork(UnitOfWork):
    def __init__(self, session: Session, *, commit: bool = True) -> None:
        self._session = session
        self._commit = commit
        self.products = SqlAlchemyProductRepository(session)
        self.customers = SqlAlchemyCustomerRepository(session)
        self.promotions = SqlAlchemyPromotionRepository(session)
        self.inventory = SqlAlchemyInventoryRepository(session)
        self.orders = SqlAlchemyOrderRepository(session)
        self.returns = SqlAlchemyReturnRepository(session)
        self.suppliers = SqlAlchemySupplierRepository(session)
        self.purchase_orders = SqlAlchemyPurchaseOrderRepository(session)
        self.events = SqlAlchemyEventRepository(session)
        self.analytics = SqlAlchemyAnalyticsRepository(session)
        self.idempotency = SqlAlchemyIdempotencyRepository(session)

    @contextmanager
    def transaction(self) -> Iterator[SqlAlchemyUnitOfWork]:
        if self._session.in_transaction() and not self._commit:
            try:
                yield self
                self._session.flush()
            except Exception:
                self._session.rollback()
                raise
            return

        try:
            yield self
            if self._commit:
                self._session.commit()
            else:
                self._session.flush()
        except Exception:
            self._session.rollback()
            raise


def unit_of_work_factory(session_factory, *, commit: bool = True):
    @contextmanager
    def factory() -> Iterator[SqlAlchemyUnitOfWork]:
        session = session_factory()
        uow = SqlAlchemyUnitOfWork(session, commit=commit)
        with uow.transaction():
            yield uow
        session.close()

    return factory
