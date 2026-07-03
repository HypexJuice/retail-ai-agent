from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from retail_agent.domain.exceptions import DomainError


@dataclass(frozen=True, slots=True)
class PolicyError:
    code: str
    message: str
    details: dict[str, Any]

    def to_tool_payload(self) -> dict[str, Any]:
        return {
            "ok": False,
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            },
        }


class PolicyGate:
    """Maps domain exceptions to structured errors for the LLM."""

    def format_error(self, exc: Exception) -> PolicyError:
        if isinstance(exc, DomainError):
            return self._from_domain_error(exc)
        return PolicyError(
            code="INTERNAL_ERROR",
            message=str(exc),
            details={"type": type(exc).__name__},
        )

    def _from_domain_error(self, exc: DomainError) -> PolicyError:
        details: dict[str, Any] = {}
        if hasattr(exc, "sku"):
            details["sku"] = exc.sku
        if hasattr(exc, "requested"):
            details["requested"] = exc.requested
        if hasattr(exc, "available"):
            details["available"] = exc.available
        if hasattr(exc, "returnable"):
            details["returnable"] = exc.returnable
        if hasattr(exc, "candidates"):
            details["candidates"] = list(exc.candidates)
        if hasattr(exc, "query"):
            details["query"] = exc.query
        if hasattr(exc, "product_id"):
            details["product_id"] = exc.product_id
        return PolicyError(code=exc.code, message=str(exc), details=details)

    def success(self, data: dict[str, Any]) -> dict[str, Any]:
        return {"ok": True, "data": data}
