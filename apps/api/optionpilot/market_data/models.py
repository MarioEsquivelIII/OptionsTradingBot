"""Market-data value objects (spec §7).

These types carry the full quote context needed to *reproduce* a decision: the
underlying quote, option bid/ask/midpoint, timestamp, IV, Greeks, volume and
open interest. Money fields are ``Decimal``; timestamps are tz-aware UTC.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, computed_field

from trading_domain.enums import OptionType
from trading_domain.money import quantize_money


class UnderlyingQuote(BaseModel):
    model_config = ConfigDict(frozen=True)

    symbol: str
    price: Decimal
    bid: Decimal
    ask: Decimal
    timestamp: datetime


class OptionContract(BaseModel):
    """A tradable option contract with its current quote + analytics."""

    model_config = ConfigDict(frozen=True)

    option_symbol: str
    underlying_symbol: str
    option_type: OptionType
    strike: Decimal
    expiration: date
    bid: Decimal
    ask: Decimal
    last: Decimal | None = None
    implied_volatility: Decimal | None = None
    delta: Decimal | None = None
    gamma: Decimal | None = None
    theta: Decimal | None = None
    vega: Decimal | None = None
    volume: int | None = None
    open_interest: int | None = None
    underlying_price: Decimal | None = None
    quote_timestamp: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def midpoint(self) -> Decimal:
        return quantize_money((self.bid + self.ask) / Decimal(2))

    @computed_field  # type: ignore[prop-decorator]
    @property
    def relative_spread(self) -> Decimal | None:
        mid = self.midpoint
        if mid <= 0:
            return None
        return (self.ask - self.bid) / mid

    def dte(self, as_of: date) -> int:
        return (self.expiration - as_of).days


class OptionQuote(BaseModel):
    """A point-in-time quote for a single option symbol."""

    model_config = ConfigDict(frozen=True)

    option_symbol: str
    bid: Decimal
    ask: Decimal
    midpoint: Decimal
    implied_volatility: Decimal | None = None
    delta: Decimal | None = None
    gamma: Decimal | None = None
    theta: Decimal | None = None
    vega: Decimal | None = None
    volume: int | None = None
    open_interest: int | None = None
    underlying_price: Decimal | None = None
    timestamp: datetime


class Bar(BaseModel):
    model_config = ConfigDict(frozen=True)

    symbol: str
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
