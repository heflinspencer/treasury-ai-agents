"""EVE figures against closed-form answers that do not use alm_models."""

import math
import unittest

from banks import DEMO_RATE, demo_usd
from eve import run_scenarios


def level_yield_value(cash_flows, rate):
    return sum(cf * math.exp(-rate * t) for t, cf in cash_flows)


def loan_value(shift):
    """100 of 5-year loans at 7%, paid half-yearly, worth 100 today."""
    own_yield = 2 * math.log(1 + 0.07 / 2)
    flows = [(k / 2, 3.5) for k in range(1, 11)] + [(5.0, 100.0)]
    return level_yield_value(flows, own_yield + shift)


def deposit_value(shift):
    """90 of deposits at 1%, 20% a year running off, 5-year horizon."""
    own_yield = 12 * math.log(1 + 0.01 / 12)
    stay = 0.8 ** (1 / 12)
    flows, balance = [], 90.0
    for month in range(1, 61):
        runoff = balance if month == 60 else balance * (1 - stay)
        flows.append((month / 12, runoff + balance * 0.01 / 12))
        balance -= runoff
    return -level_yield_value(flows, own_yield + shift)


def swap_value(shift):
    """20 of 5-year payer swap at the par rate, so worth 0 today."""
    now, then = DEMO_RATE, DEMO_RATE + shift
    fixed = 2 * (math.exp(now / 2) - 1)
    floating_leg = math.exp(now / 4 - then / 4) - math.exp(-then * 5)
    fixed_leg = sum(fixed / 2 * math.exp(-then * k / 2) for k in range(1, 11))
    return 20 * (floating_leg - fixed_leg)


EXPECTED = {
    "Fixed-rate loans": loan_value,
    "Customer deposits": deposit_value,
    "Payer swap": swap_value,
}


class TestRunScenarios(unittest.TestCase):
    def setUp(self):
        products, curve = demo_usd()
        self.result = run_scenarios(products, curve, {"up": 200, "down": -200})

    def test_base_eve_is_assets_less_deposits(self):
        # Loans 100, deposits 90, swap at market value 0
        self.assertAlmostEqual(self.result["base_eve"], 10.0, places=9)

    def test_each_product_matches_its_closed_form(self):
        for scenario, shift in (("up", 0.02), ("down", -0.02)):
            by_product = self.result["scenarios"][scenario]["by_product"]
            self.assertEqual(list(by_product), list(EXPECTED))
            for name, value in EXPECTED.items():
                with self.subTest(scenario=scenario, product=name):
                    expected = value(shift) - value(0.0)
                    self.assertAlmostEqual(by_product[name], expected, places=9)

    def test_total_is_the_sum_of_the_products(self):
        for scenario in self.result["scenarios"].values():
            total = sum(scenario["by_product"].values())
            self.assertAlmostEqual(scenario["change_in_eve"], total, places=9)

    def test_worst_scenario_has_the_lowest_change(self):
        products, curve = demo_usd()
        for shocks, worst in (
            ({"up": 200, "down": -200}, "up"),
            ({"down": -200, "up": 200}, "up"),
            ({"small": 50, "large": 200}, "large"),
        ):
            result = run_scenarios(products, curve, shocks)
            self.assertEqual(result["worst_scenario"], worst)

    def test_no_shock_changes_nothing(self):
        products, curve = demo_usd()
        result = run_scenarios(products, curve, {"none": 0})
        self.assertEqual(result["scenarios"]["none"]["change_in_eve"], 0.0)


if __name__ == "__main__":
    unittest.main()
