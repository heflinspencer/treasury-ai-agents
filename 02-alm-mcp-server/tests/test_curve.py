"""Par yields to zero rates, against answers worked out separately."""

import math
import unittest

from alm_engine.instruments import FixedRateBond

from curve import bootstrap, forward_rate

# US Treasury par yields for 30 November 2026, in percent, from
# 01-rates-research-agent/tests/fixtures/treasury_par_202611.xml
NOV_30 = {
    1 / 12: 4.28, 1.5 / 12: 4.29, 2 / 12: 4.31, 3 / 12: 4.32,
    4 / 12: 4.40, 6 / 12: 4.50, 1: 4.64, 2: 4.74, 3: 4.74, 5: 4.76,
    7: 4.83, 10: 4.93, 20: 5.35, 30: 5.31,
}
NOV_30 = {tenor: percent / 100 for tenor, percent in NOV_30.items()}


def oracle(par):
    """The same curve by bisection in plain Python, without alm_models."""
    nodes = []

    def zero_at(t):
        if t <= nodes[0][0]:
            return nodes[0][1]
        for (t0, z0), (t1, z1) in zip(nodes, nodes[1:]):
            if t <= t1:
                return z0 + (z1 - z0) * (t - t0) / (t1 - t0)
        raise AssertionError(f"no node at or after {t}")

    for tenor, rate in sorted(par.items()):
        if tenor <= 0.5:
            nodes.append((tenor, math.log(1 + rate * tenor) / tenor))
            continue
        low, high = 0.0, 0.2
        for _ in range(100):
            middle = (low + high) / 2
            nodes.append((tenor, middle))
            dates = [k / 2 for k in range(1, round(tenor * 2) + 1)]
            factors = [math.exp(-zero_at(t) * t) for t in dates]
            price = rate / 2 * sum(factors) + factors[-1]
            nodes.pop()
            low, high = (middle, high) if price > 1 else (low, middle)
        nodes.append((tenor, middle))
    return dict(nodes)


class TestBootstrap(unittest.TestCase):
    def test_two_coupon_bond_by_hand(self):
        # 6 months at 4%: 100 today grows to 102, so DF = 1 / 1.02.
        # 1 year at 5%: 2.5 x 0.980392 + 102.5 x DF = 100
        #               DF = (100 - 2.450980) / 102.5 = 0.951698
        curve = bootstrap({0.5: 0.04, 1.0: 0.05})
        self.assertAlmostEqual(curve.get_discount_factor(0.5), 0.980392, 6)
        self.assertAlmostEqual(curve.get_discount_factor(1.0), 0.951698, 6)

    def test_flat_par_curve_gives_a_flat_zero_curve(self):
        # 5% paid half-yearly is 2 x ln(1.025) continuously compounded
        par = {t: 0.05 for t in (0.5, 1, 2, 3, 5, 7, 10, 20, 30)}
        curve = bootstrap(par)
        for t in (0.5, 1, 2.25, 6, 10, 15, 30):
            with self.subTest(t=t):
                self.assertAlmostEqual(
                    curve.get_rate(t), 2 * math.log(1.025), places=10
                )

    def test_bills_pay_once_with_simple_interest(self):
        # 100 for one month at 4.28% grows to 100 x (1 + 0.0428 / 12)
        curve = bootstrap(NOV_30)
        for tenor in (t for t in NOV_30 if t <= 0.5):
            with self.subTest(tenor=tenor):
                self.assertAlmostEqual(
                    1 / curve.get_discount_factor(tenor),
                    1 + NOV_30[tenor] * tenor, places=12,
                )

    def test_every_par_bond_reprices_to_100(self):
        # Priced by the engine the scenarios use
        curve = bootstrap(NOV_30)
        for tenor in (t for t in NOV_30 if t > 0.5):
            with self.subTest(tenor=tenor):
                bond = FixedRateBond(100.0, NOV_30[tenor], tenor)
                self.assertAlmostEqual(
                    bond.present_value(curve), 100.0, places=8
                )

    def test_matches_a_separate_calculation(self):
        curve = bootstrap(NOV_30)
        for tenor, zero in oracle(NOV_30).items():
            with self.subTest(tenor=tenor):
                self.assertAlmostEqual(
                    curve.get_rate(tenor), zero, places=10
                )

    def test_rates_before_the_first_tenor_are_flat(self):
        curve = bootstrap(NOV_30)
        first = curve.get_rate(1 / 12)
        for t in (0.0, 0.01, 0.05):
            with self.subTest(t=t):
                self.assertAlmostEqual(curve.get_rate(t), first, places=12)

    def test_order_of_the_input_does_not_matter(self):
        backwards = dict(reversed(NOV_30.items()))
        self.assertEqual(
            list(bootstrap(backwards).rates), list(bootstrap(NOV_30).rates)
        )

    def test_negative_yields(self):
        curve = bootstrap({0.5: -0.005, 1: -0.004, 2: -0.002})
        bond = FixedRateBond(100.0, -0.002, 2)
        self.assertAlmostEqual(bond.present_value(curve), 100.0, places=8)

    def test_needs_a_tenor_of_six_months_or_less(self):
        # The first coupon of every bond falls at 6 months
        with self.assertRaisesRegex(ValueError, "6 months"):
            bootstrap({1: 0.05, 2: 0.05})

    def test_refuses_a_tenor_that_is_not_whole_half_years(self):
        with self.assertRaisesRegex(ValueError, "0.75"):
            bootstrap({0.5: 0.05, 0.75: 0.05})


class TestForwardRate(unittest.TestCase):
    def test_by_hand(self):
        # Factors 0.980392 at 6 months and 0.951698 at 1 year (above):
        # ln(0.980392 / 0.951698) / 0.5 = 0.059409
        curve = bootstrap({0.5: 0.04, 1.0: 0.05})
        self.assertAlmostEqual(forward_rate(curve, 0.5, 1.0), 0.059409, 5)

    def test_flat_curve_has_the_same_forward_everywhere(self):
        curve = bootstrap({t: 0.05 for t in (0.5, 1, 2, 5, 10)})
        for start, end in ((0.5, 1), (1, 2), (5, 10)):
            with self.subTest(start=start, end=end):
                self.assertAlmostEqual(
                    forward_rate(curve, start, end),
                    2 * math.log(1.025), places=10,
                )

    def test_rolling_over_earns_the_same_as_investing_to_the_end(self):
        # 5 years, then the 5y5y forward, grows to the 10-year amount
        curve = bootstrap(NOV_30)
        rolled = math.exp(
            curve.get_rate(5) * 5 + forward_rate(curve, 5, 10) * 5
        )
        self.assertAlmostEqual(
            rolled, 1 / curve.get_discount_factor(10), places=12
        )


if __name__ == "__main__":
    unittest.main()
