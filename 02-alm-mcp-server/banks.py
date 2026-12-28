"""Synthetic balance sheets. Amounts are in millions."""

import math

from alm_engine.instruments import (
    FixedRateBond,
    InterestRateSwap,
    NonMaturingDeposit,
)
from alm_engine.yield_curve import YieldCurve

DEMO_RATE = 0.045  # flat, continuously compounded; not market data


def demo_usd():
    """A three-product bank on a flat curve, to prove the server works.

    Returns ({product name: instrument}, curve). Replaced by the full
    USD bank on the Treasury curve.
    """
    curve = YieldCurve(tenors=[0.0, 30.0], rates=[DEMO_RATE, DEMO_RATE])
    par_swap_rate = 2 * (math.exp(DEMO_RATE / 2) - 1)
    loans = FixedRateBond(notional=100.0, rate=0.07, maturity=5.0)
    deposits = NonMaturingDeposit(
        notional=-90.0, rate=0.01, max_maturity=5.0, decay_rate=0.20
    )
    swap = InterestRateSwap(
        notional=20.0, fixed_rate=par_swap_rate, float_spread=0.0,
        maturity=5.0, curve=curve, is_payer=True,
    )
    # Customer products are worth their balance today: the margin in
    # the customer rate is in the discounting too. The swap has none.
    for product in (loans, deposits):
        product.calibrate_margin(curve)
    products = {
        "Fixed-rate loans": loans,
        "Customer deposits": deposits,
        "Payer swap": swap,
    }
    return products, curve
