"""Idempotent background jobs (spec §22).

Each job opens its own session and is safe to run repeatedly. Covers expiration
checks/warnings, daily account snapshots, position reconciliation, and the
automatic opportunity scanner (news-driven discovery across a universe).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from trading_domain.enums import RiskRule, Severity, TradeCycleStatus, TradingMode
from trading_domain.money import quantize_money

from ..core.providers import Providers
from ..db.models import (
    DailyAccountSnapshot,
    RecommendationOutcome,
    RiskEvent,
    TradeCycle,
    TradeRecommendation,
    TradeSignal,
    User,
    Watchlist,
    WatchlistItem,
)
from ..services.account import compute_equity

log = structlog.get_logger()


async def check_expirations(sm: async_sessionmaker, providers: Providers) -> int:
    """Warn on / flag open positions at or past expiration (never let one lapse
    unintentionally — spec §18)."""
    today = date.today()
    flagged = 0
    async with sm() as session:
        rows = await session.execute(select(TradeCycle).where(TradeCycle.current_open_quantity > 0))
        for cycle in rows.scalars().all():
            days = (cycle.expiration_date - today).days
            if days <= 2:
                session.add(
                    RiskEvent(
                        user_id=cycle.user_id,
                        trade_cycle_id=cycle.id,
                        severity=Severity.HIGH.value if days <= 0 else Severity.MEDIUM.value,
                        rule_name=RiskRule.UNSUPPORTED_CONTRACT.value,
                        description=f"Position {cycle.option_symbol} expires in {days} day(s)",
                        action_taken="Flagged for exit review",
                        context_json={"dte": days},
                    )
                )
                flagged += 1
        await session.commit()
    log.info("check_expirations", flagged=flagged)
    return flagged


async def daily_snapshot(sm: async_sessionmaker, providers: Providers) -> int:
    """Write one daily account snapshot per user (idempotent per user/mode/date)."""
    today = date.today()
    written = 0
    async with sm() as session:
        users = (await session.execute(select(User))).scalars().all()
        for user in users:
            exists = await session.execute(
                select(DailyAccountSnapshot).where(
                    DailyAccountSnapshot.user_id == user.id,
                    DailyAccountSnapshot.mode == user.current_mode,
                    DailyAccountSnapshot.snapshot_date == today,
                )
            )
            equity, unrealized = await compute_equity(session, user, providers)
            starting = Decimal(str(user.paper_starting_balance))
            peak_row = await session.execute(
                select(DailyAccountSnapshot.peak_equity).where(
                    DailyAccountSnapshot.user_id == user.id
                )
            )
            peaks = [Decimal(str(p)) for p in peak_row.scalars().all()]
            peak = max([*peaks, starting, equity])
            dd = ((equity - peak) / peak) if peak > 0 else Decimal("0")
            snap = exists.scalar_one_or_none()
            if snap is None:
                snap = DailyAccountSnapshot(
                    user_id=user.id, mode=user.current_mode, snapshot_date=today
                )
                session.add(snap)
                written += 1
            snap.starting_equity = starting
            snap.ending_equity = equity
            snap.cash = equity - unrealized
            snap.unrealized_pnl = unrealized
            snap.peak_equity = quantize_money(peak)
            snap.drawdown_percentage = quantize_money(dd)
        await session.commit()
    log.info("daily_snapshot", written=written)
    return written


async def reconcile_positions(sm: async_sessionmaker, providers: Providers) -> dict:
    """Compare DB open cycles against broker positions (spec §22)."""
    async with sm() as session:
        rows = await session.execute(
            select(TradeCycle).where(
                TradeCycle.status.in_([TradeCycleStatus.OPEN.value, TradeCycleStatus.OPENING.value])
            )
        )
        db_positions = {c.option_symbol: c.current_open_quantity for c in rows.scalars().all()}
    broker_positions = {
        p.option_symbol: p.quantity for p in await providers.paper_broker.get_positions()
    }
    mismatches = {
        s: {"db": db_positions.get(s), "broker": broker_positions.get(s)}
        for s in set(db_positions) | set(broker_positions)
        if db_positions.get(s) != broker_positions.get(s)
    }
    log.info("reconcile_positions", mismatches=len(mismatches))
    return {"checked": len(set(db_positions) | set(broker_positions)), "mismatches": mismatches}


async def _auto_trades_today(session, user: User, now: datetime) -> int:
    """Count today's autonomous (news-discovered) paper opens, for the daily cap."""
    start = datetime(now.year, now.month, now.day, tzinfo=UTC)
    result = await session.execute(
        select(func.count(TradeCycle.id))
        .join(TradeRecommendation, TradeCycle.recommendation_id == TradeRecommendation.id)
        .join(TradeSignal, TradeRecommendation.signal_id == TradeSignal.id)
        .where(
            TradeCycle.user_id == user.id,
            TradeCycle.mode == user.current_mode,
            TradeSignal.source_type == "AI_DISCOVERED",
            TradeCycle.entry_started_at >= start,
        )
    )
    return int(result.scalar_one() or 0)


async def _publish_scan_schedule(settings, now: datetime) -> None:
    """Best-effort: record last/next scan time in Redis for the dashboard countdown."""
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(settings.redis_url)
        next_at = now + timedelta(minutes=settings.scan_interval_minutes)
        await client.set("optionpilot:scan:last_run_at", now.isoformat())
        await client.set("optionpilot:scan:next_run_at", next_at.isoformat())
        await client.aclose()
    except Exception as exc:  # never let telemetry break a scan
        log.warning("scan_schedule_publish_failed", error=str(exc))


async def scan_opportunities(sm: async_sessionmaker, providers: Providers) -> int:
    """Autonomously scan a universe (settings + watchlist) for news-driven
    opportunities, persist recommendations to the feed, and — when
    ``auto_trade_enabled`` and the mode is PAPER — open the paper trade for the
    high-conviction ones.

    Every auto-trade passes TWO gates: a conviction filter (``should_auto_trade``:
    news-led, high catalyst + confidence, concrete contract) and the deterministic
    risk engine inside :class:`ExecutionService`, which is NEVER bypassed. It can
    only ever place PAPER orders; the live broker is unreachable here. Deduped so a
    ticker isn't re-analysed more than once per ``scan_dedup_hours``.
    """
    settings = providers.settings
    if not settings.scan_enabled:
        return 0
    from ..services.analysis import AnalysisService, should_auto_trade
    from ..services.execution import ExecutionService
    from ..services.learning import record_opportunity

    created = 0
    auto_traded = 0
    async with sm() as session:
        user = (
            await session.execute(select(User).order_by(User.created_at.asc()).limit(1))
        ).scalar_one_or_none()
        if user is None:
            return 0

        tickers = [t.strip().upper() for t in settings.scan_universe.split(",") if t.strip()]
        wl = await session.execute(
            select(WatchlistItem.ticker)
            .join(Watchlist, WatchlistItem.watchlist_id == Watchlist.id)
            .where(Watchlist.user_id == user.id, WatchlistItem.active.is_(True))
        )
        tickers += [t.upper() for t in wl.scalars().all()]
        universe = list(dict.fromkeys(tickers))

        now = datetime.now(UTC)
        await _publish_scan_schedule(settings, now)
        cutoff = now - timedelta(hours=settings.scan_dedup_hours)
        # Rotate through the WHOLE universe across runs: drop tickers analysed within
        # the dedup window, then take up to scan_max_tickers fresh ones this run. One
        # bulk query (not per-ticker), so a large universe stays cheap and every
        # ticker gets covered over successive runs instead of only the first N.
        recent_rows = await session.execute(
            select(TradeSignal.ticker).where(
                TradeSignal.user_id == user.id, TradeSignal.generated_at >= cutoff
            )
        )
        recent = {t.upper() for t in recent_rows.scalars().all()}
        batch = [t for t in universe if t not in recent][: settings.scan_max_tickers]

        analysis = AnalysisService(session, providers)
        auto_ok = (
            settings.auto_trade_enabled
            and TradingMode(user.current_mode) == TradingMode.PAPER
        )
        execution = ExecutionService(session, providers) if auto_ok else None
        traded_today = await _auto_trades_today(session, user, now) if auto_ok else 0

        for ticker in batch:
            try:
                output = await analysis.analyze_ticker(
                    user, ticker, requested_direction="AI_DECIDES", now=now
                )
                created += 1
            except Exception as exc:
                log.warning("scan_ticker_failed", ticker=ticker, error=str(exc))
                continue

            # --- autonomous paper trade (gated; never touches live) ---
            traded = False
            if auto_ok and traded_today < settings.auto_trade_max_per_day:
                verdict = should_auto_trade(
                    output,
                    min_catalyst=settings.auto_trade_min_catalyst,
                    min_confidence=settings.auto_trade_min_confidence,
                    require_news_led=settings.auto_trade_require_news_led,
                    require_agreement=settings.auto_trade_require_agreement,
                )
                if not verdict.trade:
                    log.info("auto_trade_skipped", ticker=ticker, reason=verdict.reason)
                else:
                    try:
                        result = await execution.open_from_recommendation(
                            user, output.recommendation, now=now
                        )
                    except Exception as exc:
                        result = None
                        log.warning("auto_trade_failed", ticker=ticker, error=str(exc))
                    if result is not None and result.approved:
                        traded = True
                        auto_traded += 1
                        traded_today += 1
                        qty = result.trade_cycle.current_open_quantity if result.trade_cycle else 0
                        log.info(
                            "auto_trade_opened",
                            ticker=ticker,
                            contract=output.recommendation.contract_symbol,
                            quantity=qty,
                            message=result.message,
                        )
                    elif result is not None:
                        log.info(
                            "auto_trade_rejected_by_risk",
                            ticker=ticker,
                            failed_rules=result.decision.failed_rules,
                        )

            # --- learning foundation: record EVERY actionable opportunity ---
            # (traded or not) so the bot can later learn which setups actually work.
            if settings.learning_enabled:
                try:
                    await record_opportunity(
                        session,
                        output,
                        underlying_price=output.signal.underlying_price,
                        was_traded=traded,
                        now=now,
                    )
                except Exception as exc:
                    log.warning("record_opportunity_failed", ticker=ticker, error=str(exc))
        await session.commit()
    log.info(
        "scan_opportunities",
        created=created,
        scanned=len(batch),
        universe=len(universe),
        auto_traded=auto_traded,
    )
    return created


async def evaluate_opportunity_outcomes(sm: async_sessionmaker, providers: Providers) -> int:
    """Re-price OPEN recommendation outcomes against the latest underlying price and
    label whether the predicted direction was right. Settles an outcome once its
    horizon (or the option expiration) passes. Analytics only — never affects
    trading. Idempotent: safe to run repeatedly. Underlying quotes are cached per
    ticker within a run to minimise data-provider calls."""
    settings = providers.settings
    if not settings.learning_enabled:
        return 0
    from ..services.learning import compute_directional_outcome

    now = datetime.now(UTC)
    updated = 0
    async with sm() as session:
        rows = (
            (
                await session.execute(
                    select(RecommendationOutcome)
                    .where(RecommendationOutcome.status == "OPEN")
                    .order_by(RecommendationOutcome.entry_at.asc())
                    .limit(settings.outcome_eval_max)
                )
            )
            .scalars()
            .all()
        )
        price_cache: dict[str, Decimal] = {}
        for o in rows:
            if o.ticker not in price_cache:
                try:
                    quote = await providers.market_data.get_underlying_quote(o.ticker)
                    price_cache[o.ticker] = Decimal(str(quote.price))
                except Exception as exc:
                    log.warning("outcome_eval_quote_failed", ticker=o.ticker, error=str(exc))
                    continue
            latest = price_cache[o.ticker]
            comp = compute_directional_outcome(o.entry_underlying_price, latest, o.direction)
            o.latest_underlying_price = latest
            o.underlying_return_pct = comp.underlying_return_pct
            o.directional_return_pct = comp.directional_return_pct
            o.direction_correct = comp.direction_correct
            o.evaluated_at = now
            reached_horizon = o.horizon_date is not None and now.date() >= o.horizon_date
            expired = o.expiration_date is not None and now.date() >= o.expiration_date
            if reached_horizon or expired:
                o.status = "SETTLED"
            updated += 1
        await session.commit()
    log.info("evaluate_opportunity_outcomes", updated=updated)
    return updated
