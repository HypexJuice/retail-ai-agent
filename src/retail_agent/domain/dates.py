from __future__ import annotations

from datetime import date, timedelta

WALK_IN_KEY = "walk_in"
WALK_IN_LABEL = "Walk-in"


def resolve_period(
    phrase: str,
    *,
    reference_date: date,
) -> tuple[date, date]:
    """Resolve common relative period phrases against a store reference date."""
    normalized = phrase.strip().lower().replace("-", "_").replace(" ", "_")
    if normalized in {"last_month", "previous_month"}:
        first_of_month = reference_date.replace(day=1)
        last_day_prev = first_of_month - timedelta(days=1)
        start = last_day_prev.replace(day=1)
        return start, last_day_prev
    if normalized in {"this_month", "current_month"}:
        start = reference_date.replace(day=1)
        return start, reference_date
    if normalized in {"last_30_days", "past_30_days", "trailing_30_days"}:
        return reference_date - timedelta(days=29), reference_date
    if normalized in {"ytd", "year_to_date"}:
        return reference_date.replace(month=1, day=1), reference_date
    raise ValueError(f"Unsupported period phrase: {phrase}")
