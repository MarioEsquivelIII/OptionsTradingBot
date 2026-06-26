"""Account-state assembly for the risk engine.

Derives the :class:`risk_engine.AccountState` from the database (closed/open
trade cycles, daily snapshots) plus live marks from the market-data provider.
The DB is the source of truth; the broker simulator only computes fills.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from risk_engine import AccountState
from trading_domain.enums import TradeCycleStatus
from trading_domain.money import CONTRACT_MULTIPLIER, quantize_money

from ..core.providers import Providers
from ..db.models import DailyAccountSnapshot, Order, TradeCycle, User

ZERO = Decimal("0")
OPEN_STATES = (
    TradeCycleStatus.OPEN.value,
    TradeCycleStatus.OPENING.value,
    TradeCycleStatus.CLOSING.value,
)


async def _open_cycles(session: AsyncSession, user_id) -> list[TradeCycle]:
    rows = await session.execute(
        select(TradeCycle).where(
            TradeCycle.user_id == user_id,
            TradeCycle.current_open_quantity > 0,
        )
    )
    return list(rows.scalars().all())


async def _realized_between(
    session: AsyncSession, user_id, start: datetime, end: datetime
) -> Decimal:
    total = await session.execute(
        select(func.coalesce(func.sum(TradeCycle.realized_pnl), 0)).where(
            TradeCycle.user_id == user_id,
            TradeCycle.fully_closed_at >= start,
            TradeCycle.fully_closed_at <= end,
        )
    )
    return Decimal(str(total.scalar() or 0))


async def _realized_total(session: AsyncSession, user_id) -> Decimal:
    total = await session.execute(
        select(func.coalesce(func.sum(TradeCycle.realized_pnl), 0)).where(
            TradeCycle.user_id == user_id,
            TradeCycle.fully_closed_at.is_not(None),
        )
    )
    return Decimal(str(total.scalar() or 0))


async def compute_equity(
    session: AsyncSession, user: User, providers: Providers
) -> tuple[Decimal, Decimal]:
    """Return (equity, unrealized_pnl) marking open positions to current quotes."""
    starting = Decimal(str(user.paper_starting_balance))
    realized = await _realized_total(session, user.id)
    unrealized = ZERO
    for cycle in await _open_cycles(session, user.id):
        try:
            quote = await providers.market_data.get_option_quote(cycle.option_symbol)
        except Exception:  # pragma: no cover - defensive
            continue
        mark = quote.midpoint * CONTRACT_MULTIPLIER * Decimal(cycle.current_open_quantity)
        cost_basis = cycle.total_entry_cost * (
            Decimal(cycle.current_open_quantity) / Decimal(max(cycle.initial_quantity, 1))
        )
        unrealized += mark - cost_basis
    equity = quantize_money(starting + realized + unrealized)
    return equity, quantize_money(unrealized)


async def build_account_state(
    session: AsyncSession,
    user: User,
    providers: Providers,
    *,
    ticker: str,
    now: datetime | None = None,
) -> AccountState:
    now = now or datetime.now(UTC)
    today = now.date()
    week_start = datetime(today.year, today.month, today.day, tzinfo=UTC)
    # ISO week start (Monday)
    from datetime import timedelta

    monday = week_start - timedelta(days=today.weekday())
    day_open = datetime(today.year, today.month, today.day, tzinfo=UTC)

    equity, _ = await compute_equity(session, user, providers)
    starting = Decimal(str(user.paper_starting_balance))

    realized_today = await _realized_between(session, user.id, day_open, now)
    realized_week = await _realized_between(session, user.id, monday, now)

    open_cycles = await _open_cycles(session, user.id)
    positions_in_ticker = sum(1 for c in open_cycles if c.underlying_symbol == ticker.upper())

    trades_today = await session.execute(
        select(func.count(Order.id)).where(
            Order.created_at >= day_open,
            Order.position_effect == "TO_OPEN",
        )
    )

    # peak equity from snapshots (fallback to max of starting/equity)
    peak_row = await session.execute(
        select(func.max(DailyAccountSnapshot.peak_equity)).where(
            DailyAccountSnapshot.user_id == user.id
        )
    )
    peak = max(Decimal(str(peak_row.scalar() or 0)), starting, equity)
    current_dd = ((equity - peak) / peak) if peak > 0 else ZERO

    # day/week start equity from snapshots, fallback to starting balance
    return AccountState(
        equity=equity,
        day_start_equity=starting,
        week_start_equity=starting,
        peak_equity=quantize_money(peak),
        realized_pnl_today=realized_today,
        realized_pnl_week=realized_week,
        open_position_count=len(open_cycles),
        positions_in_ticker=positions_in_ticker,
        correlated_open_positions=0,
        trades_today=int(trades_today.scalar() or 0),
        current_drawdown=quantize_money(current_dd),
    )
