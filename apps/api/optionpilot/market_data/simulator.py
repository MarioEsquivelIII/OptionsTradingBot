"""Deterministic market-data simulator.

The keyless default provider. It produces stable, reproducible underlying prices
and option chains (priced with the in-house Black–Scholes helper) so the whole
paper-trading flow works with no external accounts. Determinism is seeded from
the symbol, so the same symbol always yields the same base price/IV — essential
for reproducible tests and decisions.

All data is clearly synthetic and must never be presented as real market data.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from trading_domain.enums import OptionType
from trading_domain.money import quantize_money

from .blackscholes import price_and_greeks
from .models import Bar, OptionContract, OptionQuote, UnderlyingQuote
from .occ import build_occ_symbol, parse_occ_symbol

Clock = Callable[[], datetime]


def _seed_float(symbol: str, salt: str = "") -> float:
    digest = hashlib.sha256(f"{symbol.upper()}|{salt}".encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF  # 0..1


class SimulatedMarketDataProvider:
    """A deterministic, synthetic options market-data provider."""

    name = "simulator"

    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))

    # ----- underlying -----
    def base_price(self, symbol: str) -> Decimal:
        """Stable synthetic spot price in roughly $20–$520 for a symbol."""
        return quantize_money(Decimal(20) + Decimal(str(_seed_float(symbol) * 500.0)))

    def base_iv(self, symbol: str) -> float:
        """Stable synthetic implied volatility in ~0.20–0.80."""
        return 0.20 + _seed_float(symbol, "iv") * 0.60

    async def get_underlying_quote(self, symbol: str) -> UnderlyingQuote:
        price = self.base_price(symbol)
        spread = quantize_money(price * Decimal("0.0005"))
        return UnderlyingQuote(
            symbol=symbol.upper(),
            price=price,
            bid=quantize_money(price - spread),
            ask=quantize_money(price + spread),
            timestamp=self._clock(),
        )

    # ----- chains -----
    def _weekly_expirations(self, start: date, end: date) -> list[date]:
        expirations: list[date] = []
        d = start
        # advance to the next Friday
        while d.weekday() != 4:
            d += timedelta(days=1)
        while d <= end:
            expirations.append(d)
            d += timedelta(days=7)
        return expirations

    def _strikes(self, spot: Decimal) -> list[Decimal]:
        step = Decimal("5") if spot >= Decimal("100") else Decimal("2.5")
        atm = (spot / step).to_integral_value() * step
        return [atm + step * Decimal(i) for i in range(-8, 9)]

    def _contract(
        self,
        symbol: str,
        spot: Decimal,
        expiration: date,
        strike: Decimal,
        opt: OptionType,
        now: datetime,
    ) -> OptionContract:
        tte_years = max((expiration - now.date()).days, 0) / 365.0
        vol = self.base_iv(symbol)
        g = price_and_greeks(
            spot=float(spot),
            strike=float(strike),
            tte_years=tte_years,
            vol=vol,
            is_call=(opt == OptionType.CALL),
        )
        mid = Decimal(str(g.price))
        # spread widens for cheaper / further options; deterministic
        half_spread = max(mid * Decimal("0.02"), Decimal("0.02"))
        bid = quantize_money(max(mid - half_spread, Decimal("0.01")))
        ask = quantize_money(mid + half_spread)
        moneyness = abs(float(strike) - float(spot)) / float(spot)
        oi = int(2000 * max(0.05, 1.0 - moneyness * 3)) + 50
        vol_today = int(oi * 0.3) + 5
        return OptionContract(
            option_symbol=build_occ_symbol(symbol, expiration, opt, strike),
            underlying_symbol=symbol.upper(),
            option_type=opt,
            strike=quantize_money(strike),
            expiration=expiration,
            bid=bid,
            ask=ask,
            last=quantize_money(mid),
            implied_volatility=Decimal(str(round(vol, 4))),
            delta=Decimal(str(round(g.delta, 4))),
            gamma=Decimal(str(round(g.gamma, 6))),
            theta=Decimal(str(round(g.theta, 4))),
            vega=Decimal(str(round(g.vega, 4))),
            volume=vol_today,
            open_interest=oi,
            underlying_price=spot,
            quote_timestamp=now,
        )

    async def get_option_chain(
        self, symbol: str, expiration_from: date, expiration_to: date
    ) -> list[OptionContract]:
        now = self._clock()
        spot = self.base_price(symbol)
        contracts: list[OptionContract] = []
        for expiration in self._weekly_expirations(expiration_from, expiration_to):
            for strike in self._strikes(spot):
                for opt in (OptionType.CALL, OptionType.PUT):
                    contracts.append(self._contract(symbol, spot, expiration, strike, opt, now))
        return contracts

    async def get_option_quote(self, option_symbol: str) -> OptionQuote:
        parsed = parse_occ_symbol(option_symbol)
        now = self._clock()
        spot = self.base_price(parsed.underlying)
        contract = self._contract(
            parsed.underlying, spot, parsed.expiration, parsed.strike, parsed.option_type, now
        )
        return OptionQuote(
            option_symbol=option_symbol,
            bid=contract.bid,
            ask=contract.ask,
            midpoint=contract.midpoint,
            implied_volatility=contract.implied_volatility,
            delta=contract.delta,
            gamma=contract.gamma,
            theta=contract.theta,
            vega=contract.vega,
            volume=contract.volume,
            open_interest=contract.open_interest,
            underlying_price=spot,
            timestamp=now,
        )

    async def get_historical_bars(
        self, symbol: str, start: datetime, end: datetime, timeframe: str
    ) -> list[Bar]:
        """Deterministic flat-ish daily bars (synthetic). Timeframe ignored."""
        spot = self.base_price(symbol)
        bars: list[Bar] = []
        day = start.date()
        i = 0
        while day <= end.date():
            drift = Decimal(str((_seed_float(symbol, str(i)) - 0.5) * 0.04))
            close = quantize_money(spot * (Decimal(1) + drift))
            bars.append(
                Bar(
                    symbol=symbol.upper(),
                    timestamp=datetime(day.year, day.month, day.day, tzinfo=UTC),
                    open=close,
                    high=quantize_money(close * Decimal("1.01")),
                    low=quantize_money(close * Decimal("0.99")),
                    close=close,
                    volume=1_000_000 + i * 1000,
                )
            )
            day += timedelta(days=1)
            i += 1
        return bars
