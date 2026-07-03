"""Idempotent CSV seed loader for Postgres."""

from __future__ import annotations

import csv
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from retail_agent.adapters.persistence.database import get_session_factory
from retail_agent.adapters.persistence.models import (
    AgentSession,
    Customer,
    DomainEvent,
    IdempotencyKey,
    InventoryLevel,
    Order,
    OrderLine,
    PaymentMethod,
    Product,
    ProductVariant,
    Promotion,
    PromotionScopeType,
    PromotionType,
    PurchaseOrder,
    Return,
    ReturnCondition,
    Supplier,
    SupplierCatalogEntry,
)

DATA_DIR = Path(__file__).resolve().parents[4] / "data"

EXPECTED_CSV_ROWS: dict[str, int] = {
    "products.csv": 13,
    "customers.csv": 4,
    "suppliers.csv": 2,
    "supplier_catalog.csv": 7,
    "inventory.csv": 13,
    "orders.csv": 15,
    "order_lines.csv": 22,
    "returns.csv": 1,
    "promotions.csv": 1,
}


@dataclass(frozen=True)
class CsvRow:
    data: dict[str, str]


def _read_csv(filename: str) -> list[CsvRow]:
    path = DATA_DIR / filename
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return [CsvRow(data=row) for row in reader]


def _blank_to_none(value: str) -> str | None:
    stripped = value.strip()
    return stripped if stripped else None


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def _parse_decimal(value: str) -> Decimal:
    return Decimal(value)


def _upsert_rows(session: Session, table, rows: Iterable[dict], index_elements: list[str]) -> None:
    for row in rows:
        stmt = insert(table).values(**row)
        update_cols = {
            col: stmt.excluded[col]
            for col in row
            if col not in index_elements
        }
        if update_cols:
            stmt = stmt.on_conflict_do_update(
                index_elements=index_elements,
                set_=update_cols,
            )
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=index_elements)
        session.execute(stmt)


def _load_products(session: Session) -> tuple[int, int]:
    rows = _read_csv("products.csv")
    products: dict[str, dict] = {}
    variants: list[dict] = []

    for row in rows:
        data = row.data
        product_id = data["product_id"]
        if product_id not in products:
            products[product_id] = {
                "product_id": product_id,
                "product_name": data["product_name"],
                "category": data["category"],
                "retail_price": _parse_decimal(data["retail_price"]),
            }
        variants.append(
            {
                "sku": data["sku"],
                "product_id": product_id,
                "color": _blank_to_none(data["color"]),
                "size": _blank_to_none(data["size"]),
            }
        )

    _upsert_rows(session, Product.__table__, products.values(), ["product_id"])
    _upsert_rows(session, ProductVariant.__table__, variants, ["sku"])
    return len(products), len(variants)


def _load_customers(session: Session) -> int:
    rows = [
        {
            "customer_id": row.data["customer_id"],
            "name": row.data["name"],
            "email": row.data["email"],
            "joined_date": _parse_date(row.data["joined_date"]),
        }
        for row in _read_csv("customers.csv")
    ]
    _upsert_rows(session, Customer.__table__, rows, ["customer_id"])
    return len(rows)


def _load_suppliers(session: Session) -> int:
    rows = [
        {
            "supplier_id": row.data["supplier_id"],
            "supplier_name": row.data["supplier_name"],
        }
        for row in _read_csv("suppliers.csv")
    ]
    _upsert_rows(session, Supplier.__table__, rows, ["supplier_id"])
    return len(rows)


def _load_supplier_catalog(session: Session) -> int:
    rows = [
        {
            "supplier_id": row.data["supplier_id"],
            "product_id": row.data["product_id"],
            "unit_cost": _parse_decimal(row.data["unit_cost"]),
            "lead_time_days": int(row.data["lead_time_days"]),
        }
        for row in _read_csv("supplier_catalog.csv")
    ]
    _upsert_rows(
        session,
        SupplierCatalogEntry.__table__,
        rows,
        ["supplier_id", "product_id"],
    )
    return len(rows)


def _load_inventory(session: Session) -> int:
    rows = [
        {
            "sku": row.data["sku"],
            "on_hand_qty": int(row.data["on_hand_qty"]),
            "reorder_point": int(row.data["reorder_point"]),
            "reorder_qty": int(row.data["reorder_qty"]),
        }
        for row in _read_csv("inventory.csv")
    ]
    _upsert_rows(session, InventoryLevel.__table__, rows, ["sku"])
    return len(rows)


def _load_orders(session: Session) -> int:
    rows = [
        {
            "order_id": row.data["order_id"],
            "order_date": _parse_date(row.data["order_date"]),
            "customer_id": _blank_to_none(row.data["customer_id"]),
            "order_discount_pct": int(row.data["order_discount_pct"]),
            "payment_method": PaymentMethod(row.data["payment_method"]),
        }
        for row in _read_csv("orders.csv")
    ]
    _upsert_rows(session, Order.__table__, rows, ["order_id"])
    return len(rows)


def _load_order_lines(session: Session) -> int:
    rows = [
        {
            "order_id": row.data["order_id"],
            "line_no": int(row.data["line_no"]),
            "sku": row.data["sku"],
            "quantity": int(row.data["quantity"]),
            "unit_price": _parse_decimal(row.data["unit_price"]),
        }
        for row in _read_csv("order_lines.csv")
    ]
    _upsert_rows(session, OrderLine.__table__, rows, ["order_id", "line_no"])
    return len(rows)


def _load_returns(session: Session) -> int:
    rows = [
        {
            "return_id": row.data["return_id"],
            "return_date": _parse_date(row.data["return_date"]),
            "order_id": row.data["order_id"],
            "sku": row.data["sku"],
            "quantity": int(row.data["quantity"]),
            "condition": ReturnCondition(row.data["condition"]),
            "refund_amount": _parse_decimal(row.data["refund_amount"]),
        }
        for row in _read_csv("returns.csv")
    ]
    _upsert_rows(session, Return.__table__, rows, ["return_id"])
    return len(rows)


def _load_promotions(session: Session) -> int:
    rows = [
        {
            "promo_id": row.data["promo_id"],
            "description": row.data["description"],
            "type": PromotionType(row.data["type"]),
            "value": _parse_decimal(row.data["value"]),
            "scope_type": PromotionScopeType(row.data["scope_type"]),
            "scope_ref": row.data["scope_ref"],
            "start_date": _parse_date(row.data["start_date"]),
            "end_date": _parse_date(row.data["end_date"]),
        }
        for row in _read_csv("promotions.csv")
    ]
    _upsert_rows(session, Promotion.__table__, rows, ["promo_id"])
    return len(rows)


def _seed_ids(filename: str, column: str) -> set[str]:
    return {row.data[column] for row in _read_csv(filename)}


def _purge_operational_mutations(session: Session) -> None:
    """Remove REPL/test mutations not present in the CSV seed snapshot."""
    seed_order_ids = _seed_ids("orders.csv", "order_id")
    seed_return_ids = _seed_ids("returns.csv", "return_id")
    seed_promo_ids = _seed_ids("promotions.csv", "promo_id")

    session.execute(delete(DomainEvent))
    session.execute(delete(IdempotencyKey))
    session.execute(delete(AgentSession))
    session.execute(delete(PurchaseOrder))
    session.execute(delete(Return).where(Return.return_id.not_in(seed_return_ids)))
    session.execute(delete(OrderLine).where(OrderLine.order_id.not_in(seed_order_ids)))
    session.execute(delete(Order).where(Order.order_id.not_in(seed_order_ids)))
    session.execute(delete(Promotion).where(Promotion.promo_id.not_in(seed_promo_ids)))


def reset_to_seed_state() -> None:
    """Remove operational mutations and restore the CSV seed snapshot.

    Golden tests assume a pristine store as of 2026-06-19. Re-running the REPL
    or failed test commits can leave extra orders, returns, POs, and promos;
    this resets those tables before the test session.
    """
    session_factory = get_session_factory()
    with session_factory() as session:
        _purge_operational_mutations(session)
        _load_inventory(session)
        _load_orders(session)
        _load_order_lines(session)
        _load_returns(session)
        _load_promotions(session)
        session.commit()


def load_seed_data() -> dict[str, int]:
    """Load all CSV seed files idempotently. Returns table row counts."""
    session_factory = get_session_factory()
    counts: dict[str, int] = {}

    with session_factory() as session:
        _purge_operational_mutations(session)
        product_count, variant_count = _load_products(session)
        counts["products"] = product_count
        counts["product_variants"] = variant_count
        counts["customers"] = _load_customers(session)
        counts["suppliers"] = _load_suppliers(session)
        counts["supplier_catalog"] = _load_supplier_catalog(session)
        counts["inventory"] = _load_inventory(session)
        counts["orders"] = _load_orders(session)
        counts["order_lines"] = _load_order_lines(session)
        counts["returns"] = _load_returns(session)
        counts["promotions"] = _load_promotions(session)
        session.commit()

    return counts


def verify_seed_counts(counts: dict[str, int]) -> None:
    """Assert DB counts match CSV expectations."""
    session_factory = get_session_factory()
    expected_db_counts = {
        "products": 5,
        "product_variants": EXPECTED_CSV_ROWS["products.csv"],
        "customers": EXPECTED_CSV_ROWS["customers.csv"],
        "suppliers": EXPECTED_CSV_ROWS["suppliers.csv"],
        "supplier_catalog": EXPECTED_CSV_ROWS["supplier_catalog.csv"],
        "inventory": EXPECTED_CSV_ROWS["inventory.csv"],
        "orders": EXPECTED_CSV_ROWS["orders.csv"],
        "order_lines": EXPECTED_CSV_ROWS["order_lines.csv"],
        "returns": EXPECTED_CSV_ROWS["returns.csv"],
        "promotions": EXPECTED_CSV_ROWS["promotions.csv"],
    }

    for table, expected in expected_db_counts.items():
        actual = counts.get(table)
        if actual != expected:
            raise ValueError(f"{table}: expected {expected} rows from seed, got {actual}")

    with session_factory() as session:
        for model, expected in (
            (Product, expected_db_counts["products"]),
            (ProductVariant, expected_db_counts["product_variants"]),
            (Customer, expected_db_counts["customers"]),
            (Supplier, expected_db_counts["suppliers"]),
            (SupplierCatalogEntry, expected_db_counts["supplier_catalog"]),
            (InventoryLevel, expected_db_counts["inventory"]),
            (Order, expected_db_counts["orders"]),
            (OrderLine, expected_db_counts["order_lines"]),
            (Return, expected_db_counts["returns"]),
            (Promotion, expected_db_counts["promotions"]),
        ):
            db_count = session.scalar(select(func.count()).select_from(model))
            if db_count != expected:
                raise ValueError(
                    f"{model.__tablename__}: DB has {db_count} rows, expected {expected}"
                )

    for csv_name, expected in EXPECTED_CSV_ROWS.items():
        actual = len(_read_csv(csv_name))
        if actual != expected:
            raise ValueError(f"{csv_name}: expected {expected} rows, file has {actual}")
