"""Weekly rates brief: Claude calls the data tools and drafts it."""

import inspect

from boe_tool import get_boe_series
from calc_tool import difference_bp
from treasury_tool import get_treasury_par_curve

TOOL_FUNCTIONS = {
    "get_boe_series": get_boe_series,
    "get_treasury_par_curve": get_treasury_par_curve,
    "difference_bp": difference_bp,
}


def _bad_call(message: str) -> tuple[dict, bool]:
    error = {"ok": False, "error_type": "invalid_input", "message": message}
    return error, True


def dispatch(
    name: str, tool_input: dict, functions: dict = TOOL_FUNCTIONS
) -> tuple[dict, bool]:
    """Run one tool call from Claude; return (result, is_error).

    A bad call (unknown tool, unknown or missing argument) is
    returned as invalid_input without running the tool. Exceptions
    raised by the tool itself propagate: they are bugs.
    """
    func = functions.get(name)
    if func is None:
        return _bad_call(
            f"Unknown tool {name!r}; available: "
            f"{', '.join(sorted(functions))}."
        )
    params = inspect.signature(func).parameters
    unknown = sorted(set(tool_input) - set(params))
    if unknown:
        return _bad_call(
            f"Unknown argument(s) for {name}: {', '.join(unknown)}."
        )
    missing = [
        p for p, spec in params.items()
        if spec.default is inspect.Parameter.empty
        and p not in tool_input
    ]
    if missing:
        return _bad_call(
            f"Missing argument(s) for {name}: {', '.join(missing)}."
        )
    result = func(**tool_input)
    return result, result.get("ok") is False
