"""US Treasury par yields to a zero-rate curve."""

import math

from alm_engine.yield_curve import YieldCurve
from scipy.optimize import brentq

LONGEST_BILL = 0.5  # years


def bootstrap(par: dict[float, float]) -> YieldCurve:
    """Zero rates that price every par instrument at exactly 100.

    par maps a tenor in years to its par yield as a decimal. Zero
    rates are continuously compounded and linear between tenors, as
    YieldCurve assumes, and flat before the first tenor.

    Up to 6 months: one payment, with simple interest. Treasury does
    not document this, so it is our assumption. Beyond that: a bond
    with half-yearly coupons, solved one tenor at a time, shortest
    first, because each depends only on the tenors before it.
    """
    tenors, zeros = [], []
    for tenor, rate in sorted(par.items()):
        if tenor <= LONGEST_BILL:
            zero = math.log(1 + rate * tenor) / tenor
        elif not tenors:
            raise ValueError(
                "The curve needs a tenor of 6 months or less: every "
                "bond pays its first coupon at 6 months."
            )
        else:
            zero = _solve_bond(tenor, rate, tenors, zeros)
        tenors.append(tenor)
        zeros.append(zero)
    return _curve(tenors, zeros)


def forward_rate(curve: YieldCurve, start: float, end: float) -> float:
    """The rate for start to end years that today's curve implies.

    Continuously compounded. Investing to start and rolling over at
    this rate earns the same as investing to end.
    """
    grown_to_end = curve.get_rate(end) * end
    grown_to_start = curve.get_rate(start) * start
    return (grown_to_end - grown_to_start) / (end - start)


def _curve(tenors: list, zeros: list) -> YieldCurve:
    """The curve, with the first zero rate carried back to today."""
    return YieldCurve([0.0, *tenors], [zeros[0], *zeros])


def _solve_bond(tenor, rate, tenors, zeros) -> float:
    """The zero rate at tenor that prices its par bond at 1."""
    periods = round(tenor * 2)
    if abs(tenor * 2 - periods) > 1e-9:
        raise ValueError(f"Tenor {tenor} is not a whole number of half years.")

    def pricing_error(zero):
        curve = _curve([*tenors, tenor], [*zeros, zero])
        factors = [
            curve.get_discount_factor(k / 2) for k in range(1, periods + 1)
        ]
        return rate / 2 * sum(factors) + factors[-1] - 1

    return brentq(pricing_error, -0.5, 1.0, xtol=1e-14)
