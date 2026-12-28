"""MCP server: lets Claude run ALM scenarios on synthetic banks.

Started by a client over stdio. Never print to stdout here: stdout
carries the protocol.
"""

from typing import Literal

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from banks import DEMO_RATE, demo_usd
from eve import run_scenarios

mcp = MCPServer("alm-tools")

SHOCKS_USD = {"parallel_up": 200, "parallel_down": -200}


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


if __name__ == "__main__":
    mcp.run()
