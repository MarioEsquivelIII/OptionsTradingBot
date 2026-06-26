"""Pure, deterministic fill-simulation logic (spec §8).

Separated from the stateful broker so it can be tested in isolation. The policy
is intentionally *pessimistic*: you never get the midpoint for free.

For a BUY (paying premium):
    fill = midpoint + aggressiveness × half_spread   (+ extra slippage)
For a SELL (receiving premium):
    fill = midpoint − aggressiveness × half_spread   (− extra slippage)

A fill only occurs when the resulting price is reachable under the limit:
* BUY fills only if ``fill_price <= limit_price``
* SELL fills only if ``fill_price >= limit_price``

Invariant: a reported fill price is ALWAYS within [bid, ask]. We never report a
fill that would be impossible under the stored quote.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from trading_domain.enums import OrderSide
from trading_domain.money import quantize_money

ZERO = Decimal("0")


@dataclass(frozen=True)
class FillOutcome:
    filled: bool
    fill_price: Decimal | None
    fill_quantity: int
    slippage_per_share: Decimal
    reason: str


def simulate_fill(
    *,
    side: OrderSide,
    quantity: int,
    limit_price: Decimal,
    bid: Decimal,
    ask: Decimal,
    aggressiveness: Decimal = Decimal("0.75"),
    extra_slippage_bps: int = 0,
    available_liquidity: int | None = None,
) -> FillOutcome:
    """Compute whether and at what price/quantity an order fills.

    ``available_liquidity`` caps the fill quantity to model partial fills; when
    ``None`` the order fills fully (if reachable).
    """
    if quantity <= 0:
        return FillOutcome(False, None, 0, ZERO, "non-positive quantity")
    if bid <= ZERO or ask <= ZERO or ask < bid:
        return FillOutcome(False, None, 0, ZERO, "invalid quote (crossed or non-positive)")

    midpoint = (bid + ask) / Decimal(2)
    half_spread = (ask - bid) / Decimal(2)
    extra = midpoint * (Decimal(extra_slippage_bps) / Decimal(10_000))

    if side == OrderSide.BUY:
        raw = midpoint + aggressiveness * half_spread + extra
        fill_price = quantize_money(min(raw, ask))  # never pay above the ask
        reachable = fill_price <= limit_price
    else:  # SELL
        raw = midpoint - aggressiveness * half_spread - extra
        fill_price = quantize_money(max(raw, bid))  # never sell below the bid
        reachable = fill_price >= limit_price

    if not reachable:
        return FillOutcome(False, None, 0, ZERO, "limit price not reachable")

    fill_qty = (
        quantity if available_liquidity is None else min(quantity, max(available_liquidity, 0))
    )
    if fill_qty <= 0:
        return FillOutcome(False, None, 0, ZERO, "no liquidity available")

    slippage = quantize_money((fill_price - midpoint).copy_abs())
    reason = "filled" if fill_qty == quantity else "partial fill"
    return FillOutcome(True, fill_price, fill_qty, slippage, reason)
