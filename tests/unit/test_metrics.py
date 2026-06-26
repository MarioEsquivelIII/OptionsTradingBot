"""Unit tests for the §5 performance-metrics calculations.

These numbers drive the dashboard and the promotion gates, so the tests pin down
exact Decimal values, the breakeven band, win-rate (breakeven excluded), profit
factor, expectancy and drawdown.
"""

from __future__ import annotations

from decimal import Decimal

from trading_domain.enums import TradeOutcome
from trading_domain.metrics import (
    DEFAULT_BREAKEVEN_TOLERANCE_PCT,
    TradeRecord,
    breakeven_rate,
    classify_outcome,
    current_streak,
    dollar_expectancy,
    drawdown,
    initial_capital_at_risk,
    largest_profit_concentration,
    net_realized_pnl,
    profit_factor,
    r_expectancy,
    r_multiple,
    summarize,
    win_rate,
)


def _t(pnl: str, risk: str, outcome: TradeOutcome, ticker: str = "AAA") -> TradeRecord:
    return TradeRecord(Decimal(pnl), Decimal(risk), outcome, ticker)


# --- per-trade primitives --------------------------------------------------
def test_net_realized_pnl_subtracts_all_costs() -> None:
    pnl = net_realized_pnl(
        closing_proceeds=Decimal("705.00"),
        opening_cost=Decimal("235.00"),
        broker_fees=Decimal("1.30"),
        regulatory_fees=Decimal("0.20"),
        slippage=Decimal("3.00"),
    )
    assert pnl == Decimal("465.50")


def test_initial_capital_at_risk_is_premium_plus_fees() -> None:
    assert initial_capital_at_risk(Decimal("235.00"), Decimal("0.65")) == Decimal("235.65")


def test_r_multiple_basic_and_undefined() -> None:
    assert r_multiple(Decimal("235.00"), Decimal("235.00")) == Decimal("1.0000")
    assert r_multiple(Decimal("117.50"), Decimal("235.00")) == Decimal("0.5000")
    assert r_multiple(Decimal("10"), Decimal("0")) is None


def test_classify_outcome_breakeven_band() -> None:
    risk = Decimal("235.00")
    band = risk * DEFAULT_BREAKEVEN_TOLERANCE_PCT  # 0.235
    assert classify_outcome(band + Decimal("0.01"), risk) == TradeOutcome.WIN
    assert classify_outcome(-(band + Decimal("0.01")), risk) == TradeOutcome.LOSS
    assert classify_outcome(band, risk) == TradeOutcome.BREAKEVEN
    assert classify_outcome(Decimal("0"), risk) == TradeOutcome.BREAKEVEN


# --- aggregate metrics -----------------------------------------------------
def test_win_rate_excludes_breakeven() -> None:
    trades = [
        _t("100", "200", TradeOutcome.WIN),
        _t("100", "200", TradeOutcome.WIN),
        _t("-50", "200", TradeOutcome.LOSS),
        _t("0", "200", TradeOutcome.BREAKEVEN),
    ]
    # 2 wins, 1 loss, breakeven excluded -> 2/3
    assert win_rate(trades) == Decimal("0.6667")
    assert breakeven_rate(trades) == Decimal("0.2500")


def test_win_rate_none_without_decisive_trades() -> None:
    assert win_rate([_t("0", "200", TradeOutcome.BREAKEVEN)]) is None


def test_profit_factor() -> None:
    trades = [
        _t("300", "200", TradeOutcome.WIN),
        _t("100", "200", TradeOutcome.WIN),
        _t("-200", "200", TradeOutcome.LOSS),
    ]
    # gross profit 400 / gross loss 200 = 2.0
    assert profit_factor(trades) == Decimal("2.0000")


def test_profit_factor_none_when_no_losses() -> None:
    assert profit_factor([_t("100", "200", TradeOutcome.WIN)]) is None


def test_dollar_expectancy() -> None:
    trades = [
        _t("100", "200", TradeOutcome.WIN),
        _t("100", "200", TradeOutcome.WIN),
        _t("-100", "200", TradeOutcome.LOSS),
    ]
    # win_rate 2/3, avg_win 100, loss_rate 1/3, avg_loss 100
    # (0.6667*100) - (0.3333*100) ~= 33.33 (uses quantised win_rate)
    assert dollar_expectancy(trades) == Decimal("33.34")


def test_r_expectancy_average_of_r_multiples() -> None:
    trades = [
        _t("200", "200", TradeOutcome.WIN),  # r = 1
        _t("-100", "200", TradeOutcome.LOSS),  # r = -0.5
    ]
    assert r_expectancy(trades) == Decimal("0.2500")


def test_drawdown_from_equity_peaks() -> None:
    curve = [Decimal("100000"), Decimal("110000"), Decimal("99000"), Decimal("104500")]
    result = drawdown(curve)
    # peak 110000, trough 99000 -> (99000-110000)/110000 = -0.1
    assert result.max_drawdown == Decimal("-0.1000")
    # current: (104500-110000)/110000 = -0.05
    assert result.current_drawdown == Decimal("-0.0500")
    assert result.peak_equity == Decimal("110000.00")


def test_drawdown_empty_curve() -> None:
    result = drawdown([])
    assert result.max_drawdown == Decimal("0")


def test_current_streak_signed() -> None:
    wins = [_t("1", "1", TradeOutcome.WIN), _t("1", "1", TradeOutcome.WIN)]
    assert current_streak(wins) == 2
    losses = [_t("1", "1", TradeOutcome.WIN), _t("-1", "1", TradeOutcome.LOSS)]
    assert current_streak(losses) == -1
    assert current_streak([_t("0", "1", TradeOutcome.BREAKEVEN)]) == 0


def test_largest_profit_concentration() -> None:
    trades = [
        _t("900", "200", TradeOutcome.WIN),
        _t("100", "200", TradeOutcome.WIN),
    ]
    assert largest_profit_concentration(trades) == Decimal("0.9000")


def test_summarize_end_to_end() -> None:
    trades = [
        _t("200", "200", TradeOutcome.WIN),
        _t("-100", "200", TradeOutcome.LOSS),
        _t("0.10", "200", TradeOutcome.BREAKEVEN),
    ]
    curve = [Decimal("100000"), Decimal("100200"), Decimal("100100"), Decimal("100100.10")]
    s = summarize(trades, curve, open_trades=2)
    assert s.completed_trades == 3
    assert s.open_trades == 2
    assert s.wins == 1
    assert s.losses == 1
    assert s.breakevens == 1
    assert s.net_pnl == Decimal("100.10")
    assert s.win_rate == Decimal("0.5000")
