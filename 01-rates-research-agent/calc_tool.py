"""Arithmetic for the brief, so no figure is computed by the model."""

import re
from decimal import Decimal

# Same pattern as _VALUE in treasury_tool.py; to be shared later.
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def _error(message: str) -> dict:
    return {"ok": False, "error_type": "invalid_input", "message": message}


def _check(a, b, example: str) -> dict | None:
    """The invalid_input error for the first bad argument, or None."""
    for name, value in (("a", a), ("b", b)):
        if not isinstance(value, str) or not _NUMBER.fullmatch(value):
            return _error(
                f"{name} must be a number as a string, such as "
                f"'{example}'; got {value!r}."
            )
    return None


def _text(value: Decimal) -> str:
    """Plain decimal text with only the decimals needed."""
    text = f"{value:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def difference_bp(a: str, b: str) -> dict:
    """Return a minus b, in basis points, computed exactly.

    a and b are percentages as strings, copied from tool results
    (e.g. "4.91"). Use it for spreads (10y minus 2y) and changes
    (latest minus earlier).
    """
    error = _check(a, b, "4.91")
    if error:
        return error
    diff = (Decimal(a) - Decimal(b)) * 100
    return {"ok": True, "a": a, "b": b, "difference_bp": _text(diff)}


def subtract_bp(a: str, b: str) -> dict:
    """Return a minus b where both are already in basis points.

    For the change in a spread: a and b are difference_bp results
    (e.g. "21" and "18"). No scaling.
    """
    error = _check(a, b, "21")
    if error:
        return error
    diff = Decimal(a) - Decimal(b)
    return {"ok": True, "a": a, "b": b, "difference_bp": _text(diff)}
