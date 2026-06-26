"""Decimal money utilities.

Financial values in OptionPilot are ALWAYS ``Decimal``. Floating point is never
used for stored currency calculations (spec §28). This module centralises the
quantisation and arithmetic helpers so rounding is consistent everywhere.

Conventions
-----------
* Currency amounts are quantised to cents (2 dp) for storage/display.
* Option premiums are priced per share; an option contract represents
  ``CONTRACT_MULTIPLIER`` (100) shares. Use :func:`contract_cost` to convert a
  per-share premium into the dollar cost of N contracts.
* Intermediate ratios (R-multiples, percentages) keep more precision and are
  only rounded for presentation.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

type Number = int | str | float | Decimal

#: Shares represented by one standard US equity/ETF option contract.
CONTRACT_MULTIPLIER: Decimal = Decimal("100")

CENTS = Decimal("0.01")
PERCENT_PLACES = Decimal("0.0001")
ZERO = Decimal("0")


def to_decimal(value: Number) -> Decimal:
    """Coerce a value to ``Decimal`` safely.

    ``float`` inputs are routed through ``str`` so we capture the intended
    decimal value (e.g. ``0.1``) rather than its binary approximation. ``None``
    is rejected loudly rather than silently becoming zero.
    """
    if value is None:  # type: ignore[comparison-overlap]
        raise ValueError("Cannot convert None to Decimal")
    if isinstance(value, Decimal):
        return value
    try:
        if isinstance(value, float):
            return Decimal(str(value))
        return Decimal(value)
    except (InvalidOperation, TypeError) as exc:  # pragma: no cover - defensive
        raise ValueError(f"Invalid monetary value: {value!r}") from exc


def quantize_money(value: Number) -> Decimal:
    """Round a currency amount to cents using bankers-safe HALF_UP."""
    return to_decimal(value).quantize(CENTS, rounding=ROUND_HALF_UP)


def quantize_ratio(value: Number) -> Decimal:
    """Round a ratio/percentage to 4 dp for presentation."""
    return to_decimal(value).quantize(PERCENT_PLACES, rounding=ROUND_HALF_UP)


def contract_cost(per_share_premium: Number, quantity: Number) -> Decimal:
    """Dollar cost/proceeds for ``quantity`` contracts at a per-share premium.

    Example: a $2.35 premium on 1 contract = 2.35 * 100 = $235.00.
    """
    premium = to_decimal(per_share_premium)
    qty = to_decimal(quantity)
    return quantize_money(premium * CONTRACT_MULTIPLIER * qty)


def safe_div(numerator: Number, denominator: Number) -> Decimal | None:
    """Divide two decimals, returning ``None`` on division by zero.

    Used by metrics where a zero denominator is a meaningful "undefined" rather
    than an error (e.g. profit factor with no losing trades).
    """
    num = to_decimal(numerator)
    den = to_decimal(denominator)
    if den == ZERO:
        return None
    return num / den


def pct(part: Number, whole: Number) -> Decimal | None:
    """Return ``part / whole`` as a ratio (0..1 typical), or ``None`` if whole is 0."""
    return safe_div(part, whole)
