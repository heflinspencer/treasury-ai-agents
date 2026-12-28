"""Change in economic value of equity (EVE) under rate shocks."""

from alm_engine.yield_curve import YieldCurve


def run_scenarios(products: dict, curve, shocks: dict[str, int]) -> dict:
    """Value every product on the curve and again under each shock.

    shocks maps a scenario name to a parallel shift in basis points.
    Figures are unrounded, in the products' own units.
    """
    base = {name: p.present_value(curve) for name, p in products.items()}
    scenarios = {}
    for scenario, shift_bp in shocks.items():
        shocked = YieldCurve(curve.tenors, curve.rates + shift_bp / 10_000)
        by_product = {
            name: p.present_value(shocked) - base[name]
            for name, p in products.items()
        }
        scenarios[scenario] = {
            "shift_bp": shift_bp,
            "change_in_eve": sum(by_product.values()),
            "by_product": by_product,
        }
    return {
        "base_eve": sum(base.values()),
        "scenarios": scenarios,
        "worst_scenario": min(
            scenarios, key=lambda s: scenarios[s]["change_in_eve"]
        ),
    }
