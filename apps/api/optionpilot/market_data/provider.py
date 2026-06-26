"""Provider-agnostic market-data interface (spec §7).

The rest of the system depends on this Protocol, never on a concrete vendor, so
providers (deterministic simulator, Alpaca, …) are interchangeable. Persist the
returned quotes to reproduce every decision.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Protocol, runtime_checkable

from .models import Bar, OptionContract, OptionQuote, UnderlyingQuote


@runtime_checkable
class MarketDataProvider(Protocol):
    name: str

    async def get_underlying_quote(self, symbol: str) -> UnderlyingQuote: ...

    async def get_option_chain(
        self, symbol: str, expiration_from: date, expiration_to: date
    ) -> list[OptionContract]: ...

    async def get_option_quote(self, option_symbol: str) -> OptionQuote: ...

    async def get_historical_bars(
        self, symbol: str, start: datetime, end: datetime, timeframe: str
    ) -> list[Bar]: ...
