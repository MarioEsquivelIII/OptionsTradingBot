"""Unit tests for the Alpaca response parsers (pure, no network)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from optionpilot.market_data.alpaca import (
    _parse_ts,
    parse_bar,
    parse_option_snapshot,
    parse_underlying_snapshot,
)
from trading_domain.enums import OptionType


def test_parse_ts_handles_z_and_nanoseconds() -> None:
    dt = _parse_ts("2026-06-23T19:59:59.123456789Z")
    assert dt.year == 2026 and dt.month == 6 and dt.day == 23
    assert dt.tzinfo is not None  # tz-aware UTC
    assert dt.microsecond == 123456  # nanoseconds trimmed to micros


def test_parse_underlying_snapshot() -> None:
    payload = {
        "latestTrade": {"p": 189.5, "s": 100, "t": "2026-06-23T19:59:59.5Z"},
        "latestQuote": {"bp": 189.45, "ap": 189.55, "t": "2026-06-23T19:59:59Z"},
    }
    q = parse_underlying_snapshot("AAPL", payload)
    assert q.symbol == "AAPL"
    assert q.price == Decimal("189.50")
    assert q.bid == Decimal("189.45")
    assert q.ask == Decimal("189.55")


def test_parse_option_snapshot_merges_greeks_and_oi() -> None:
    snap = {
        "latestQuote": {"bp": 5.10, "ap": 5.30, "t": "2026-06-23T19:59:00Z"},
        "latestTrade": {"p": 5.20, "s": 12, "t": "2026-06-23T19:58:00Z"},
        "greeks": {"delta": 0.52, "gamma": 0.03, "theta": -0.04, "vega": 0.12, "rho": 0.01},
        "impliedVolatility": 0.345,
    }
    c = parse_option_snapshot(
        "AAPL260717C00190000",
        snap,
        open_interest=1500,
        underlying_price=Decimal("189.50"),
    )
    assert c.underlying_symbol == "AAPL"
    assert c.option_type == OptionType.CALL
    assert c.strike == Decimal("190.00")
    assert c.expiration == date(2026, 7, 17)
    assert c.bid == Decimal("5.10")
    assert c.ask == Decimal("5.30")
    assert c.midpoint == Decimal("5.20")
    assert c.delta == Decimal("0.52")
    assert c.implied_volatility == Decimal("0.345")
    assert c.open_interest == 1500
    assert c.volume == 12
    assert c.underlying_price == Decimal("189.50")


def test_parse_option_snapshot_tolerates_missing_greeks() -> None:
    snap = {"latestQuote": {"bp": 1.0, "ap": 1.2, "t": "2026-06-23T19:59:00Z"}}
    c = parse_option_snapshot("MSFT260918P00400000", snap)
    assert c.option_type == OptionType.PUT
    assert c.delta is None and c.implied_volatility is None
    assert c.open_interest is None
    assert c.midpoint == Decimal("1.10")


def test_parse_bar() -> None:
    bar = parse_bar(
        "AAPL",
        {"t": "2026-06-20T04:00:00Z", "o": 188, "h": 190, "l": 187, "c": 189, "v": 1_000_000},
    )
    assert bar.close == Decimal("189")
    assert bar.volume == 1_000_000
    assert bar.high == Decimal("190")
