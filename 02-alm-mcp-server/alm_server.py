"""MCP server: lets Claude run ALM scenarios on synthetic banks.

Started by a client over stdio. Never print to stdout here: stdout
carries the protocol.
"""

from datetime import date, datetime, timezone
from typing import Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from banks import DEMO_RATE, demo_usd
from curve import bootstrap, forward_rate
from eve import run_scenarios
from rates_source import (
    TREASURY_SOURCE,
    SourceDataError,
    build_treasury_url,
    par_curve_on,
    tenor_years,
    treasury_today,
)

mcp = MCPServer("alm-tools")

SHOCKS_USD = {"parallel_up": 200, "parallel_down": -200}

# Start and end in years. Both ends are published tenors: anywhere else a
# forward depends far more on the interpolation method than on the data.
FORWARDS = ((1, 2), (2, 3), (3, 5), (5, 10), (10, 20), (20, 30))


def money(value: float) -> str:
    """Two decimals as text, without a negative zero."""
    text = f"{value:.2f}"
    return "0.00" if text == "-0.00" else text


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
def run_eve_scenarios(balance_sheet: Literal["demo_usd"]) -> dict:
    """Change in a synthetic bank's economic value of equity (EVE)
    when interest rates move, in total and by product.

    Use it for any question about interest rate risk, EVE or how a
    rate rise or fall affects one of these banks. One call runs
    every scenario. Figures are text, in the unit given: quote them
    exactly and never work out a figure yourself. A negative change
    is a loss. worst_scenario is already worked out. Read
    'assumptions' and mention any that matter to the answer.

    It runs parallel shifts of +200bp and -200bp only. For any other
    shock, say it is not available: do not scale these results.
    It covers value only: no net interest income (NII) or liquidity.
    """
    products, curve = demo_usd()
    result = run_scenarios(products, curve, SHOCKS_USD)
    return {
        "ok": True,
        "balance_sheet": balance_sheet,
        "unit": "USD millions",
        "curve": f"Flat {DEMO_RATE:.2%}: a demo curve, not market data",
        "base_eve": money(result["base_eve"]),
        "scenarios": [
            {
                "scenario": name,
                "shift_bp": s["shift_bp"],
                "change_in_eve": money(s["change_in_eve"]),
                "by_product": {
                    product: money(change)
                    for product, change in s["by_product"].items()
                },
            }
            for name, s in result["scenarios"].items()
        ],
        "worst_scenario": result["worst_scenario"],
        "assumptions": [
            "The balance sheet is synthetic.",
            "Only parallel shifts are run so far.",
            "Loans do not prepay.",
            "Deposits run off at 20% a year for 5 years and their rate "
            "does not change when market rates move.",
            "Customer margins are in both the cash flows and the "
            "discounting, and do not change under a shock.",
        ],
    }


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
def get_zero_curve(curve_date: date) -> dict:
    """US Treasury zero rates and forward rates for one day.

    Use it for any question about the level or shape of the US
    Treasury curve, zero (spot) rates or forwards such as 5y5y.
    curve_date is YYYY-MM-DD. Figures are text, in percent: quote
    them exactly and never work out a figure yourself. Read
    'assumptions' and mention any that matter to the answer.

    Treasury publishes on US business days only. If there is no curve
    for the day, the error names the nearest earlier one: tell the
    user before using a different date. If rates are unavailable, say
    so: never give rates from memory.
    US dollars only: no sterling curve.
    """
    today = treasury_today(datetime.now(timezone.utc))
    try:
        par = par_curve_on(curve_date, today)
    except SourceDataError as exc:
        raise ToolError(str(exc)) from exc
    years = {tenor: tenor_years(tenor) for tenor in par}
    curve = bootstrap({years[t]: float(par[t]) / 100 for t in par})
    return {
        "ok": True,
        "curve_date": str(curve_date),
        "unit": "percent a year",
        "source": TREASURY_SOURCE,
        "source_url": build_treasury_url(f"{curve_date:%Y%m}"),
        "rates": [
            {
                "tenor": tenor,
                "par_yield": par[tenor],
                "zero_rate": money(curve.get_rate(years[tenor]) * 100),
            }
            for tenor in par
        ],
        "forwards": [
            {
                "forward": f"{start}y{end - start}y",
                "meaning": f"{end - start}-year rate starting in "
                           f"{start} year{'s' if start > 1 else ''}",
                "rate": money(forward_rate(curve, start, end) * 100),
            }
            for start, end in FORWARDS
            if {start, end} <= set(years.values())
        ],
        "assumptions": [
            "Zero and forward rates are continuously compounded; par "
            "yields are half-yearly (bond-equivalent). Do not compare "
            "one with the other directly.",
            "Forwards are what this curve implies, not a forecast.",
            "Treasury publishes par yields to 2 decimals. On 30 November "
            "2026 that rounding could move a zero rate by up to 1.5bp "
            "and a forward by up to about 5bp.",
            "Zero rates are linear between tenors. Beyond 10 years the "
            "method matters: on 30 November 2026, two others moved zero "
            "rates by up to 3bp, and 10y10y and 20y10y by about 5bp.",
            "Tenors up to 6 months are treated as one payment with "
            "simple interest, which Treasury does not document.",
        ],
    }


if __name__ == "__main__":
    mcp.run()
