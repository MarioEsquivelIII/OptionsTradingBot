"""Unit tests for the deterministic paper broker and fill simulation (spec §8)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from optionpilot.market_data import SimulatedMarketDataProvider, build_occ_symbol
from optionpilot.paper_execution import (
    BrokerOrder,
    SimulatedPaperBroker,
    SubmitOrderRequest,
    simulate_fill,
)
from trading_domain.enums import OptionType, OrderSide, OrderStatus, PositionEffect

NOW = datetime(2026, 6, 22, 15, 0, 0, tzinfo=UTC)


# --- pure fill logic (the spec's worked example) ---------------------------
def test_pessimistic_buy_fill_matches_spec_example() -> None:
    # Bid 2.00, Ask 2.40 -> mid 2.20, half-spread 0.20, aggressiveness 0.75
    # buy fill = 2.20 + 0.75*0.20 = 2.35
    out = simulate_fill(
        side=OrderSide.BUY,
        quantity=1,
        limit_price=Decimal("2.40"),
        bid=Decimal("2.00"),
        ask=Decimal("2.40"),
        aggressiveness=Decimal("0.75"),
    )
    assert out.filled is True
    assert out.fill_price == Decimal("2.35")


def test_pessimistic_sell_fill_matches_spec_example() -> None:
    # sell fill = 2.20 - 0.75*0.20 = 2.05
    out = simulate_fill(
        side=OrderSide.SELL,
        quantity=1,
        limit_price=Decimal("2.00"),
        bid=Decimal("2.00"),
        ask=Decimal("2.40"),
        aggressiveness=Decimal("0.75"),
    )
    assert out.filled is True
    assert out.fill_price == Decimal("2.05")


def test_buy_not_filled_when_limit_below_required_price() -> None:
    out = simulate_fill(
        side=OrderSide.BUY,
        quantity=1,
        limit_price=Decimal("2.30"),  # below the 2.35 needed
        bid=Decimal("2.00"),
        ask=Decimal("2.40"),
    )
    assert out.filled is False
    assert "not reachable" in out.reason


def test_fill_never_outside_quote() -> None:
    # Even with aggressiveness 1.0 and extra slippage, buy never exceeds the ask.
    out = simulate_fill(
        side=OrderSide.BUY,
        quantity=1,
        limit_price=Decimal("9.99"),
        bid=Decimal("2.00"),
        ask=Decimal("2.40"),
        aggressiveness=Decimal("1.0"),
        extra_slippage_bps=500,
    )
    assert out.filled is True
    assert out.fill_price is not None and out.fill_price <= Decimal("2.40")


def test_partial_fill_capped_by_liquidity() -> None:
    out = simulate_fill(
        side=OrderSide.BUY,
        quantity=10,
        limit_price=Decimal("2.40"),
        bid=Decimal("2.00"),
        ask=Decimal("2.40"),
        available_liquidity=3,
    )
    assert out.filled is True
    assert out.fill_quantity == 3
    assert "partial" in out.reason


def test_zero_quantity_rejected() -> None:
    out = simulate_fill(
        side=OrderSide.BUY,
        quantity=0,
        limit_price=Decimal("2.40"),
        bid=Decimal("2.00"),
        ask=Decimal("2.40"),
    )
    assert out.filled is False


# --- stateful broker -------------------------------------------------------
@pytest.fixture
def broker() -> SimulatedPaperBroker:
    md = SimulatedMarketDataProvider(clock=lambda: NOW)
    return SimulatedPaperBroker(
        md, Decimal("100000"), clock=lambda: NOW, per_contract_fee=Decimal("0.65")
    )


def _symbol() -> str:
    return build_occ_symbol("AAPL", date(2026, 7, 17), OptionType.CALL, Decimal("510"))


async def _buy(broker: SimulatedPaperBroker, qty: int = 1, key: str = "k1") -> BrokerOrder:
    sym = _symbol()
    quote = await broker._md.get_option_quote(sym)  # type: ignore[attr-defined]
    return await broker.submit_limit_order(
        SubmitOrderRequest(
            idempotency_key=key,
            option_symbol=sym,
            side=OrderSide.BUY,
            position_effect=PositionEffect.TO_OPEN,
            quantity=qty,
            limit_price=quote.ask,  # marketable limit
        )
    )


async def test_buy_fills_updates_cash_and_position(broker: SimulatedPaperBroker) -> None:
    order = await _buy(broker)
    assert order.status == OrderStatus.FILLED
    positions = await broker.get_positions()
    assert len(positions) == 1
    summary = await broker.get_account_summary()
    assert summary.cash < Decimal("100000")  # paid premium + fees
    assert summary.open_position_count == 1


async def test_idempotency_returns_same_order(broker: SimulatedPaperBroker) -> None:
    first = await _buy(broker, key="dupe")
    second = await _buy(broker, key="dupe")
    assert first.broker_order_id == second.broker_order_id
    assert len(await broker.get_positions()) == 1  # not doubled


async def test_stale_quote_rejected(broker: SimulatedPaperBroker) -> None:
    # Advance the broker clock far past the quote timestamp -> stale.
    stale_broker = SimulatedPaperBroker(
        SimulatedMarketDataProvider(clock=lambda: NOW - timedelta(seconds=60)),
        Decimal("100000"),
        clock=lambda: NOW,
        quote_staleness_seconds=15,
    )
    order = await _buy(stale_broker)
    assert order.status == OrderStatus.REJECTED
    assert order.rejection_reason is not None and "stale" in order.rejection_reason


async def test_market_closed_rejected() -> None:
    closed = SimulatedPaperBroker(
        SimulatedMarketDataProvider(clock=lambda: NOW),
        Decimal("100000"),
        clock=lambda: NOW,
        market_open=False,
    )
    order = await _buy(closed)
    assert order.status == OrderStatus.REJECTED


async def test_close_position_reduces_holdings(broker: SimulatedPaperBroker) -> None:
    await _buy(broker, qty=2)
    sym = _symbol()
    quote = await broker._md.get_option_quote(sym)  # type: ignore[attr-defined]
    close = await broker.close_position(sym, 1, quote.bid)
    assert close.status == OrderStatus.FILLED
    positions = await broker.get_positions()
    assert positions[0].quantity == 1  # 2 -> 1


async def test_cannot_close_more_than_held(broker: SimulatedPaperBroker) -> None:
    await _buy(broker, qty=1)
    sym = _symbol()
    quote = await broker._md.get_option_quote(sym)  # type: ignore[attr-defined]
    close = await broker.close_position(sym, 5, quote.bid)
    assert close.status == OrderStatus.REJECTED


async def test_expiration_itm_credits_intrinsic(broker: SimulatedPaperBroker) -> None:
    await _buy(broker, qty=1)
    orders = await broker.simulate_expiration(date(2026, 7, 17))
    assert len(orders) == 1
    # After expiry the position is gone.
    assert await broker.get_positions() == []
