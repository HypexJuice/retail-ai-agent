from __future__ import annotations

SIZE_ALIASES: dict[str, str] = {
    "small": "S",
    "medium": "M",
    "large": "L",
    "extra large": "XL",
    "xl": "XL",
    "s": "S",
    "m": "M",
    "l": "L",
}


def normalize_size(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    return SIZE_ALIASES.get(stripped.lower(), stripped.upper())
