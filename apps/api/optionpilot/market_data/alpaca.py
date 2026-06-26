"""Alpaca market-data adapter (real options data) — spec §7.

Implements :class:`MarketDataProvider` against Alpaca's official endpoints:

* underlying snapshot   GET {data}/v2/stocks/{symbol}/snapshot
* option chain snapshot GET {data}/v1beta1/options/snapshots/{underlying}  (quote + Greeks + IV)
* option contracts      GET {trading}/v2/options/contracts  (open interest, strike, expiry)
* historical bars       GET {data}/v2/stocks/{symbol}/bars

Greeks/IV come from the snapshot; open interest from the contracts endpoint;
the two are merged by OCC symbol. Feature-flagged: only used when
``MARKET_DATA_PROVIDER=alpaca`` and ``ALPACA_*`` keys are set (paper keys only —
never live execution). Pure parser functions are unit-tested without network.

NOTE: this provides real DATA. Paper orders still execute through the
deterministic :class:`SimulatedPaperBroker` (pessimistic fills) fed by these real
quotes, unless an Alpaca paper-broker adapter is wired (documented follow-up).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import httpx
import structlog

from trading_domain.money import quantize_money, to_decimal

from .models import Bar, OptionContract, OptionQuote, UnderlyingQuote
from .occ import parse_occ_symbol

log = structlog.get_logger()


def _parse_ts(raw: str | None) -> datetime:
    """Parse an Alpaca RFC3339 timestamp into a tz-aware UTC datetime.

    Tolerates a trailing ``Z`` and nanosecond precision (trimmed to micros).
    """
    if not raw:
        return datetime.now(UTC)
    text = raw.replace("Z", "+00:00")
    # Trim fractional seconds to 6 digits (Python can't parse 9).
    if "." in text:
        head, _, tail = text.partition(".")
        digits = ""
        rest = ""
        for i, ch in enumerate(tail):
            if ch.isdigit():
                digits += ch
            else:
                rest = tail[i:]
                break
        text = f"{head}.{digits[:6]}{rest}"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return datetime.now(UTC)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _d(value: Any) -> Decimal | None:
    return to_decimal(value) if value is not None else None


def parse_underlying_snapshot(symbol: str, payload: dict) -> UnderlyingQuote:
    """Build an :class:`UnderlyingQuote` from an Alpaca stock snapshot."""
    quote = payload.get("latestQuote") or {}
    trade = payload.get("latestTrade") or {}
    bid = _d(quote.get("bp")) or Decimal("0")
    ask = _d(quote.get("ap")) or Decimal("0")
    price = _d(trade.get("p"))
    if price is None:
        price = quantize_money((bid + ask) / Decimal(2)) if (bid and ask) else (bid or ask)
    ts = _parse_ts(trade.get("t") or quote.get("t"))
    return UnderlyingQuote(
        symbol=symbol.upper(),
        price=quantize_money(price),
        bid=quantize_money(bid or price),
        ask=quantize_money(ask or price),
        timestamp=ts,
    )


def parse_option_snapshot(
    option_symbol: str,
    snap: dict,
    *,
    open_interest: int | None = None,
    underlying_price: Decimal | None = None,
) -> OptionContract:
    """Build an :class:`OptionContract` from an Alpaca option snapshot + OI."""
    parsed = parse_occ_symbol(option_symbol)
    quote = snap.get("latestQuote") or {}
    trade = snap.get("latestTrade") or {}
    greeks = snap.get("greeks") or {}
    bid = _d(quote.get("bp")) or Decimal("0")
    ask = _d(quote.get("ap")) or Decimal("0")
    return OptionContract(
        option_symbol=option_symbol,
        underlying_symbol=parsed.underlying,
        option_type=parsed.option_type,
        strike=quantize_money(parsed.strike),
        expiration=parsed.expiration,
        bid=quantize_money(bid),
        ask=quantize_money(ask),
        last=_d(trade.get("p")),
        implied_volatility=_d(snap.get("impliedVolatility")),
        delta=_d(greeks.get("delta")),
        gamma=_d(greeks.get("gamma")),
        theta=_d(greeks.get("theta")),
        vega=_d(greeks.get("vega")),
        volume=(trade.get("s") if isinstance(trade.get("s"), int) else None),
        open_interest=open_interest,
        underlying_price=underlying_price,
        quote_timestamp=_parse_ts(quote.get("t") or trade.get("t")),
    )


def parse_bar(symbol: str, bar: dict) -> Bar:
    return Bar(
        symbol=symbol.upper(),
        timestamp=_parse_ts(bar.get("t")),
        open=to_decimal(bar.get("o", 0)),
        high=to_decimal(bar.get("h", 0)),
        low=to_decimal(bar.get("l", 0)),
        close=to_decimal(bar.get("c", 0)),
        volume=int(bar.get("v", 0)),
    )


class AlpacaMarketDataProvider:
    name = "alpaca"

    def __init__(self, settings: Any) -> None:
        self._data_base = settings.alpaca_data_base_url.rstrip("/")
        self._trading_base = settings.alpaca_paper_base_url.rstrip("/")
        self._stock_feed = getattr(settings, "alpaca_stock_feed", "iex")
        self._option_feed = getattr(settings, "alpaca_option_feed", "indicative")
        self._headers = {
            "APCA-API-KEY-ID": settings.alpaca_api_key,
            "APCA-API-SECRET-KEY": settings.alpaca_api_secret,
            "accept": "application/json",
        }
        self._timeout = httpx.Timeout(15.0)

    async def _get(self, base: str, path: str, params: dict | None = None) -> dict:
        async with httpx.AsyncClient(timeout=self._timeout, headers=self._headers) as client:
            resp = await client.get(f"{base}{path}", params=params or {})
            resp.raise_for_status()
            return resp.json()

    async def get_underlying_quote(self, symbol: str) -> UnderlyingQuote:
        data = await self._get(
            self._data_base, f"/v2/stocks/{symbol.upper()}/snapshot", {"feed": self._stock_feed}
        )
        return parse_underlying_snapshot(symbol, data)

    async def _open_interest_map(
        self, symbol: str, expiration_from: date, expiration_to: date
    ) -> dict[str, int]:
        """Fetch open interest per contract from the trading contracts endpoint."""
        oi: dict[str, int] = {}
        page_token: str | None = None
        for _ in range(10):  # bounded pagination
            params = {
                "underlying_symbol": symbol.upper(),
                "expiration_date_gte": expiration_from.isoformat(),
                "expiration_date_lte": expiration_to.isoformat(),
                "limit": 1000,
            }
            if page_token:
                params["page_token"] = page_token
            data = await self._get(self._trading_base, "/v2/options/contracts", params)
            for c in data.get("option_contracts", []):
                if c.get("open_interest") is not None and c.get("symbol"):
                    oi[c["symbol"]] = int(c["open_interest"])
            page_token = data.get("next_page_token")
            if not page_token:
                break
        return oi

    async def get_option_chain(
        self, symbol: str, expiration_from: date, expiration_to: date
    ) -> list[OptionContract]:
        underlying = await self.get_underlying_quote(symbol)
        oi_map = await self._open_interest_map(symbol, expiration_from, expiration_to)

        contracts: list[OptionContract] = []
        page_token: str | None = None
        for _ in range(10):
            params = {
                "feed": self._option_feed,
                "limit": 1000,
                "expiration_date_gte": expiration_from.isoformat(),
                "expiration_date_lte": expiration_to.isoformat(),
            }
            if page_token:
                params["page_token"] = page_token
            data = await self._get(
                self._data_base, f"/v1beta1/options/snapshots/{symbol.upper()}", params
            )
            for opt_symbol, snap in (data.get("snapshots") or {}).items():
                try:
                    contracts.append(
                        parse_option_snapshot(
                            opt_symbol,
                            snap,
                            open_interest=oi_map.get(opt_symbol),
                            underlying_price=underlying.price,
                        )
                    )
                except (ValueError, KeyError):
                    continue
            page_token = data.get("next_page_token")
            if not page_token:
                break
        return contracts

    async def get_option_quote(self, option_symbol: str) -> OptionQuote:
        data = await self._get(
            self._data_base,
            "/v1beta1/options/snapshots",
            {"symbols": option_symbol, "feed": self._option_feed},
        )
        snap = (data.get("snapshots") or {}).get(option_symbol, {})
        contract = parse_option_snapshot(option_symbol, snap)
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
            underlying_price=contract.underlying_price,
            timestamp=contract.quote_timestamp,
        )

    async def get_historical_bars(
        self, symbol: str, start: datetime, end: datetime, timeframe: str
    ) -> list[Bar]:
        tf = {"1Day": "1Day", "1Hour": "1Hour", "1Min": "1Min"}.get(timeframe, "1Day")
        data = await self._get(
            self._data_base,
            f"/v2/stocks/{symbol.upper()}/bars",
            {
                "timeframe": tf,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "limit": 10000,
                "feed": self._stock_feed,
            },
        )
        return [parse_bar(symbol, b) for b in data.get("bars", [])]
