"""Performance metrics service.

Builds :class:`trading_domain.metrics.TradeRecord` lists from closed trade cycles
and computes the headline metrics, equity curve, drawdown, and a few breakdowns
used by the dashboard. All math is delegated to the tested ``trading_domain``
calc library.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import TradeCycleStatus, TradeOutcome
from trading_domain.metrics import TradeRecord, drawdown, summarize
from trading_domain.money import quantize_money

from ..db.models import TradeCycle, User


async def _closed_cycles(session: AsyncSession, user_id) -> list[TradeCycle]:
    rows = await session.execute(
        select(TradeCycle)
        .where(TradeCycle.user_id == user_id, TradeCycle.status == TradeCycleStatus.CLOSED.value)
        .order_by(TradeCycle.fully_closed_at.asc())
    )
    return list(rows.scalars().all())


async def _open_count(session: AsyncSession, user_id) -> int:
    rows = await session.execute(
        select(TradeCycle).where(
            TradeCycle.user_id == user_id, TradeCycle.current_open_quantity > 0
        )
    )
    return len(list(rows.scalars().all()))


def _records(cycles: list[TradeCycle]) -> list[TradeRecord]:
    return [
        TradeRecord(
            realized_pnl=Decimal(str(c.realized_pnl)),
            initial_risk=Decimal(str(c.initial_risk)),
            outcome=TradeOutcome(c.outcome),
            ticker=c.underlying_symbol,
        )
        for c in cycles
    ]


async def performance_summary(session: AsyncSession, user: User) -> dict:
    cycles = await _closed_cycles(session, user.id)
    records = _records(cycles)
    starting = Decimal(str(user.paper_starting_balance))

    equity_points: list[dict] = [{"label": "start", "equity": str(starting)}]
    running = starting
    equity_values: list[Decimal] = [starting]
    for c in cycles:
        running = quantize_money(running + Decimal(str(c.realized_pnl)))
        equity_values.append(running)
        equity_points.append(
            {
                "label": c.fully_closed_at.isoformat() if c.fully_closed_at else "",
                "equity": str(running),
                "ticker": c.underlying_symbol,
                "pnl": str(c.realized_pnl),
            }
        )

    summary = summarize(records, equity_values, open_trades=await _open_count(session, user.id))
    dd = drawdown(equity_values)

    by_ticker: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    calls_pnl = Decimal("0")
    puts_pnl = Decimal("0")
    for c in cycles:
        by_ticker[c.underlying_symbol] += Decimal(str(c.realized_pnl))
        if c.option_type == "CALL":
            calls_pnl += Decimal(str(c.realized_pnl))
        else:
            puts_pnl += Decimal(str(c.realized_pnl))

    return {
        "mode": user.current_mode,
        "completed_trades": summary.completed_trades,
        "open_trades": summary.open_trades,
        "wins": summary.wins,
        "losses": summary.losses,
        "breakevens": summary.breakevens,
        "net_pnl": str(summary.net_pnl),
        "total_return": str(quantize_money(summary.net_pnl / starting)) if starting else "0",
        "win_rate": str(summary.win_rate) if summary.win_rate is not None else None,
        "breakeven_rate": str(summary.breakeven_rate)
        if summary.breakeven_rate is not None
        else None,
        "profit_factor": str(summary.profit_factor) if summary.profit_factor is not None else None,
        "average_win": str(summary.average_win),
        "average_loss": str(summary.average_loss),
        "dollar_expectancy": str(summary.dollar_expectancy),
        "r_expectancy": str(summary.r_expectancy),
        "max_drawdown": str(dd.max_drawdown),
        "current_drawdown": str(dd.current_drawdown),
        "current_streak": summary.current_streak,
        "starting_balance": str(starting),
        "current_equity": str(running),
        "equity_curve": equity_points,
        "by_ticker": {k: str(v) for k, v in by_ticker.items()},
        "calls_vs_puts": {"calls": str(calls_pnl), "puts": str(puts_pnl)},
        "distribution": {
            "WIN": summary.wins,
            "LOSS": summary.losses,
            "BREAKEVEN": summary.breakevens,
        },
    }
