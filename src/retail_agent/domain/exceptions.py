from __future__ import annotations


class DomainError(Exception):
    code: str

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class InsufficientStockError(DomainError):
    def __init__(self, sku: str, requested: int, available: int) -> None:
        self.sku = sku
        self.requested = requested
        self.available = available
        super().__init__(
            "INSUFFICIENT_STOCK",
            f"Insufficient stock for {sku}: requested {requested}, available {available}",
        )


class AmbiguityError(DomainError):
    def __init__(self, candidates: list[str] | tuple[str, ...]) -> None:
        self.candidates = tuple(candidates)
        super().__init__(
            "AMBIGUOUS_PRODUCT",
            f"Ambiguous product match; candidates: {', '.join(self.candidates)}",
        )


class ProductNotFoundError(DomainError):
    def __init__(self, query: str) -> None:
        self.query = query
        super().__init__("PRODUCT_NOT_FOUND", f"No product match for: {query}")


class ReturnQtyExceededError(DomainError):
    def __init__(self, sku: str, requested: int, returnable: int) -> None:
        self.sku = sku
        self.requested = requested
        self.returnable = returnable
        super().__init__(
            "RETURN_QTY_EXCEEDED",
            f"Return quantity exceeded for {sku}: requested {requested}, returnable {returnable}",
        )


class SupplierIneligibleError(DomainError):
    def __init__(self, product_id: str, max_lead_time_days: int) -> None:
        self.product_id = product_id
        super().__init__(
            "SUPPLIER_INELIGIBLE",
            f"No supplier for {product_id} with lead time <= {max_lead_time_days} days",
        )
