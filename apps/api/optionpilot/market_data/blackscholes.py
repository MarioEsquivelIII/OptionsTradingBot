"""A small, dependency-free Black–Scholes pricer.

Used only by the deterministic market-data *simulator* to generate realistic
synthetic premiums and Greeks (so the paper-trading flow behaves sensibly with
no external data). It is NOT a trading model and is never used for real pricing.

Math is done in float and converted to Decimal at the boundary; these are
simulated quotes, not stored currency calculations.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

SQRT_2 = math.sqrt(2.0)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / SQRT_2))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


@dataclass(frozen=True)
class Greeks:
    price: float
    delta: float
    gamma: float
    theta: float  # per day
    vega: float  # per 1 vol point (1%)


def price_and_greeks(
    *,
    spot: float,
    strike: float,
    tte_years: float,
    vol: float,
    rate: float = 0.04,
    is_call: bool,
) -> Greeks:
    """Black–Scholes price + Greeks for a European option.

    Degenerate inputs (near-zero time or vol) fall back to intrinsic value with
    a delta of 0/1 so the simulator never divides by zero.
    """
    tte_years = max(tte_years, 1e-6)
    vol = max(vol, 1e-4)
    sqrt_t = math.sqrt(tte_years)
    d1 = (math.log(spot / strike) + (rate + 0.5 * vol * vol) * tte_years) / (vol * sqrt_t)
    d2 = d1 - vol * sqrt_t
    discount = math.exp(-rate * tte_years)
    pdf_d1 = _norm_pdf(d1)

    if is_call:
        price = spot * _norm_cdf(d1) - strike * discount * _norm_cdf(d2)
        delta = _norm_cdf(d1)
        theta = -(spot * pdf_d1 * vol) / (2.0 * sqrt_t) - rate * strike * discount * _norm_cdf(d2)
    else:
        price = strike * discount * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
        delta = _norm_cdf(d1) - 1.0
        theta = -(spot * pdf_d1 * vol) / (2.0 * sqrt_t) + rate * strike * discount * _norm_cdf(-d2)

    gamma = pdf_d1 / (spot * vol * sqrt_t)
    vega = spot * pdf_d1 * sqrt_t / 100.0  # per 1% vol move
    return Greeks(
        price=max(price, 0.01),
        delta=delta,
        gamma=gamma,
        theta=theta / 365.0,
        vega=vega,
    )
