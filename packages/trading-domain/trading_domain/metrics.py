"""Deterministic performance metrics (spec §5).

Every function here is pure and operates on ``Decimal`` inputs. These are the
numbers shown on the dashboard and consumed by the promotion gates, so they are
exhaustively unit-tested. No floating point is used for currency.

Definitions implemented:
* net realized P&L, initial capital at risk, R-multiple
* win/loss/breakeven classification (configurable ±tolerance)
* win rate (breakeven excluded), breakeven rate
* profit factor
* dollar expectancy and R expectancy
* maximum & current drawdown from an equity curve
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from .enums import TradeOutcome
from .money import ZERO, quantize_money, quantize_ratio, safe_div, to_decimal

DEFAULT_BREAKEVEN_TOLERANCE_PCT = Decimal("0.001")  # ±0.10% of initial capital at risk


# --------------------------------------------------------------------------- #
# Per-trade primitives
# --------------------------------------------------------------------------- #
def net_realized_pnl(
    closing_proceeds: Decimal,
    opening_cost: Decimal,
    broker_fees: Decimal = ZERO,
    regulatory_fees: Decimal = ZERO,
    slippage: Decimal = ZERO,
) -> Decimal:
    """Net realized P&L = proceeds − opening cost − all fees − slippage."""
    result = (
        to_decimal(closing_proceeds)
        - to_decimal(opening_cost)
        - to_decimal(broker_fees)
        - to_decimal(regulatory_fees)
        - to_decimal(slippage)
    )
    return quantize_money(result)


def initial_capital_at_risk(premium_paid: Decimal, entry_fees: Decimal = ZERO) -> Decimal:
    """For a long call/put: premium paid + entry fees (the maximum loss)."""
    return quantize_money(to_decimal(premium_paid) + to_decimal(entry_fees))


def r_multiple(net_pnl: Decimal, initial_risk: Decimal) -> Decimal | None:
    """R-multiple = net realized P&L ÷ initial capital at risk.

    Returns ``None`` when initial risk is zero (undefined).
    """
    ratio = safe_div(net_pnl, initial_risk)
    return None if ratio is None else quantize_ratio(ratio)


def classify_outcome(
    net_pnl: Decimal,
    initial_risk: Decimal,
    tolerance_pct: Decimal = DEFAULT_BREAKEVEN_TOLERANCE_PCT,
) -> TradeOutcome:
    """Classify a *closed* trade as WIN / LOSS / BREAKEVEN.

    The breakeven band is ``±(tolerance_pct × initial_risk)``. A P&L strictly
    above the band is a WIN, strictly below the negative band is a LOSS,
    otherwise BREAKEVEN.
    """
    pnl = to_decimal(net_pnl)
    band = (to_decimal(initial_risk).copy_abs() * to_decimal(tolerance_pct)).copy_abs()
    if pnl > band:
        return TradeOutcome.WIN
    if pnl < -band:
        return TradeOutcome.LOSS
    return TradeOutcome.BREAKEVEN


# --------------------------------------------------------------------------- #
# Trade record used by aggregate metrics
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TradeRecord:
    """A completed trade cycle as far as metrics are concerned."""

    realized_pnl: Decimal
    initial_risk: Decimal
    outcome: TradeOutcome
    ticker: str | None = None

    @property
    def r(self) -> Decimal | None:
        return r_multiple(self.realized_pnl, self.initial_risk)


# --------------------------------------------------------------------------- #
# Aggregate metrics
# --------------------------------------------------------------------------- #
def profit_factor(trades: Sequence[TradeRecord]) -> Decimal | None:
    """Sum of winning profits ÷ |sum of losing losses|.

    ``None`` when there are no losses (undefined / infinite). A finite value of
    0 is returned only when there are no winners but there are losers.
    """
    gross_profit = sum((t.realized_pnl for t in trades if t.outcome == TradeOutcome.WIN), ZERO)
    gross_loss = sum((t.realized_pnl for t in trades if t.outcome == TradeOutcome.LOSS), ZERO)
    ratio = safe_div(gross_profit, gross_loss.copy_abs())
    return None if ratio is None else quantize_ratio(ratio)


def win_rate(trades: Sequence[TradeRecord]) -> Decimal | None:
    """Wins ÷ (wins + losses). Breakeven trades are excluded from the denominator."""
    wins = sum(1 for t in trades if t.outcome == TradeOutcome.WIN)
    losses = sum(1 for t in trades if t.outcome == TradeOutcome.LOSS)
    ratio = safe_div(wins, wins + losses)
    return None if ratio is None else quantize_ratio(ratio)


def breakeven_rate(trades: Sequence[TradeRecord]) -> Decimal | None:
    """Breakeven trades ÷ all classified trades (win+loss+breakeven)."""
    classified = [
        t
        for t in trades
        if t.outcome in (TradeOutcome.WIN, TradeOutcome.LOSS, TradeOutcome.BREAKEVEN)
    ]
    breakevens = sum(1 for t in classified if t.outcome == TradeOutcome.BREAKEVEN)
    ratio = safe_div(breakevens, len(classified))
    return None if ratio is None else quantize_ratio(ratio)


def average_win(trades: Sequence[TradeRecord]) -> Decimal:
    wins = [t.realized_pnl for t in trades if t.outcome == TradeOutcome.WIN]
    if not wins:
        return ZERO
    return quantize_money(sum(wins, ZERO) / Decimal(len(wins)))


def average_loss(trades: Sequence[TradeRecord]) -> Decimal:
    """Average losing trade as a POSITIVE magnitude (absolute value)."""
    losses = [t.realized_pnl for t in trades if t.outcome == TradeOutcome.LOSS]
    if not losses:
        return ZERO
    return quantize_money((sum(losses, ZERO) / Decimal(len(losses))).copy_abs())


def dollar_expectancy(trades: Sequence[TradeRecord]) -> Decimal:
    """(win_rate × avg_win) − (loss_rate × avg_loss), over decisive trades.

    ``loss_rate = 1 − win_rate`` across wins+losses (breakeven excluded, matching
    :func:`win_rate`). Returns 0 when there are no decisive trades.
    """
    wr = win_rate(trades)
    if wr is None:
        return ZERO
    lr = Decimal(1) - wr
    expectancy = (wr * average_win(trades)) - (lr * average_loss(trades))
    return quantize_money(expectancy)


def r_expectancy(trades: Sequence[TradeRecord]) -> Decimal:
    """Average R-multiple across all completed trades with defined initial risk."""
    rs = [t.r for t in trades if t.r is not None]
    if not rs:
        return ZERO
    return quantize_ratio(sum(rs, ZERO) / Decimal(len(rs)))


@dataclass(frozen=True)
class DrawdownResult:
    max_drawdown: Decimal  # most negative (e.g. -0.1234 == -12.34%)
    current_drawdown: Decimal
    peak_equity: Decimal


def drawdown(equity_curve: Sequence[Decimal]) -> DrawdownResult:
    """Compute max and current drawdown from an ordered equity series.

    Drawdown(t) = (equity(t) − peak(t)) / peak(t) where peak(t) is the running
    maximum. Both values are ≤ 0 (a decline). An empty/zero curve yields zeros.
    """
    if not equity_curve:
        return DrawdownResult(ZERO, ZERO, ZERO)
    peak = to_decimal(equity_curve[0])
    max_dd = ZERO
    current_dd = ZERO
    for raw in equity_curve:
        equity = to_decimal(raw)
        if equity > peak:
            peak = equity
        if peak > ZERO:
            dd = (equity - peak) / peak
        else:
            dd = ZERO
        current_dd = dd
        if dd < max_dd:
            max_dd = dd
    return DrawdownResult(
        max_drawdown=quantize_ratio(max_dd),
        current_drawdown=quantize_ratio(current_dd),
        peak_equity=quantize_money(peak),
    )


def current_streak(trades: Sequence[TradeRecord]) -> int:
    """Signed current streak from the most recent trades.

    Positive => consecutive wins, negative => consecutive losses, 0 => last trade
    was breakeven or there are no trades. Breakeven breaks a streak.
    """
    streak = 0
    for t in reversed(list(trades)):
        if t.outcome == TradeOutcome.WIN:
            if streak < 0:
                break
            streak += 1
        elif t.outcome == TradeOutcome.LOSS:
            if streak > 0:
                break
            streak -= 1
        else:
            break
    return streak


def largest_profit_concentration(trades: Sequence[TradeRecord]) -> Decimal | None:
    """Share of total gross profit attributable to the single best trade.

    Used by promotion gates ("no single trade responsible for an excessive share
    of total profit"). ``None`` when there is no positive profit.
    """
    wins = [t.realized_pnl for t in trades if t.realized_pnl > ZERO]
    total = sum(wins, ZERO)
    if total <= ZERO:
        return None
    return quantize_ratio(max(wins) / total)


@dataclass
class PerformanceSummary:
    """All headline metrics for a set of completed trades + equity curve."""

    completed_trades: int = 0
    open_trades: int = 0
    wins: int = 0
    losses: int = 0
    breakevens: int = 0
    net_pnl: Decimal = ZERO
    win_rate: Decimal | None = None
    breakeven_rate: Decimal | None = None
    profit_factor: Decimal | None = None
    average_win: Decimal = ZERO
    average_loss: Decimal = ZERO
    dollar_expectancy: Decimal = ZERO
    r_expectancy: Decimal = ZERO
    max_drawdown: Decimal = ZERO
    current_drawdown: Decimal = ZERO
    current_streak: int = 0
    metrics_extra: dict[str, object] = field(default_factory=dict)


def summarize(
    trades: Sequence[TradeRecord],
    equity_curve: Sequence[Decimal] | None = None,
    open_trades: int = 0,
) -> PerformanceSummary:
    """Compute a full :class:`PerformanceSummary` in one pass."""
    dd = drawdown(equity_curve or [])
    net = quantize_money(sum((t.realized_pnl for t in trades), ZERO))
    return PerformanceSummary(
        completed_trades=len(trades),
        open_trades=open_trades,
        wins=sum(1 for t in trades if t.outcome == TradeOutcome.WIN),
        losses=sum(1 for t in trades if t.outcome == TradeOutcome.LOSS),
        breakevens=sum(1 for t in trades if t.outcome == TradeOutcome.BREAKEVEN),
        net_pnl=net,
        win_rate=win_rate(trades),
        breakeven_rate=breakeven_rate(trades),
        profit_factor=profit_factor(trades),
        average_win=average_win(trades),
        average_loss=average_loss(trades),
        dollar_expectancy=dollar_expectancy(trades),
        r_expectancy=r_expectancy(trades),
        max_drawdown=dd.max_drawdown,
        current_drawdown=dd.current_drawdown,
        current_streak=current_streak(trades),
    )
