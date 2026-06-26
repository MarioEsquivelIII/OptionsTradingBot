"""Unit tests for the option-selection engine and the baseline signal model."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal

from optionpilot.market_data import SimulatedMarketDataProvider
from optionpilot.option_selection import SelectionConfig, select_contract
from optionpilot.signal_engine import build_features, predict
from trading_domain.enums import RecommendedAction, SignalDirection

AS_OF = date(2026, 6, 22)
CLOCK = datetime(2026, 6, 22, 15, 0, tzinfo=UTC)


def _chain() -> list:
    md = SimulatedMarketDataProvider(clock=lambda: CLOCK)
    return asyncio.run(md.get_option_chain("AAPL", date(2026, 7, 1), date(2026, 8, 15)))


def test_bullish_signal_selects_a_call() -> None:
    result = select_contract(direction=SignalDirection.BULLISH, chain=_chain(), as_of=AS_OF)
    assert result.action == RecommendedAction.BUY_CALL
    assert result.selected is not None
    assert result.selected.contract.option_type.value == "CALL"
    assert result.selected.max_loss_per_contract > 0


def test_bearish_signal_selects_a_put() -> None:
    result = select_contract(direction=SignalDirection.BEARISH, chain=_chain(), as_of=AS_OF)
    assert result.action == RecommendedAction.BUY_PUT
    assert result.selected is not None
    assert result.selected.contract.option_type.value == "PUT"


def test_neutral_signal_watches() -> None:
    result = select_contract(direction=SignalDirection.NEUTRAL, chain=_chain(), as_of=AS_OF)
    assert result.action == RecommendedAction.WATCH
    assert result.selected is None


def test_no_acceptable_contract_yields_no_trade() -> None:
    # Impossible liquidity requirement -> everything rejected -> NO_TRADE.
    cfg = SelectionConfig(min_open_interest=10_000_000)
    result = select_contract(
        direction=SignalDirection.BULLISH, chain=_chain(), as_of=AS_OF, config=cfg
    )
    assert result.action == RecommendedAction.NO_TRADE
    assert result.selected is None
    assert len(result.rejected) > 0


def test_expensive_premium_relative_to_move_is_rejected() -> None:
    # Tiny expected move cannot justify the premium -> NO_TRADE with reasons.
    result = select_contract(
        direction=SignalDirection.BULLISH,
        chain=_chain(),
        as_of=AS_OF,
        expected_move_pct=Decimal("0.001"),
        underlying_price=Decimal("511"),
    )
    assert result.action == RecommendedAction.NO_TRADE
    assert any("expected move" in r.reason for r in result.rejected)


# --- signal model ----------------------------------------------------------
def test_uptrend_features_predict_bullish() -> None:
    from optionpilot.market_data.models import Bar

    closes = [100 + i * 0.8 for i in range(70)]  # steady uptrend
    bars = [
        Bar(
            symbol="AAA",
            timestamp=datetime(2026, 1, 1, tzinfo=UTC),
            open=Decimal(str(c)),
            high=Decimal(str(c)),
            low=Decimal(str(c)),
            close=Decimal(str(c)),
            volume=1_000_000,
        )
        for c in closes
    ]
    pred = predict(build_features(bars))
    assert pred.direction == SignalDirection.BULLISH
    assert pred.probability_up > 0.55
    assert pred.expected_move_pct >= 0


def test_flat_features_are_neutral() -> None:
    from optionpilot.market_data.models import Bar

    bars = [
        Bar(
            symbol="AAA",
            timestamp=datetime(2026, 1, 1, tzinfo=UTC),
            open=Decimal("100"),
            high=Decimal("100"),
            low=Decimal("100"),
            close=Decimal("100"),
            volume=1_000_000,
        )
        for _ in range(70)
    ]
    pred = predict(build_features(bars))
    assert pred.direction == SignalDirection.NEUTRAL
