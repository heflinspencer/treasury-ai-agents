"""Arithmetic for the brief, so no figure is computed by the model."""

import re
from decimal import Decimal

# Same pattern as _VALUE in treasury_tool.py; to be shared later.
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def _error(message: str) -> dict:
    return {"ok": False, "error_type": "invalid_input", "message": message}


def difference_bp(a: str, b: str) -> dict:
    """Return a minus b, in basis points, computed exactly.

    a and b are percentages as strings, copied from tool results
    (e.g. "4.91"). Use it for spreads (10y minus 2y) and changes
    (latest minus earlier).
    """
    for name, value in (("a", a), ("b", b)):
        if not isinstance(value, str) or not _NUMBER.fullmatch(value):
            return _error(
                f"{name} must be a number as a string, such as "
                f"'4.91'; got {value!r}."
            )
    diff = (Decimal(a) - Decimal(b)) * 100
    text = f"{diff:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return {"ok": True, "a": a, "b": b, "difference_bp": text}
