"""Labelled DEMO data generators (spec §24).

Inserts realistic-looking but clearly synthetic data so the dashboard has content
out of the box: completed winning/losing/breakeven/partial trades, news events
with sources + impacts, risk events, and a readiness panel that is LOCKED (far
fewer than 200 trades). NEVER presented as real market data.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import (
    EventType,
    RelationshipType,
    Severity,
    SourceTier,
    TradeCycleStatus,
    TradeOutcome,
    VerificationStatus,
)
from trading_domain.metrics import classify_outcome, r_multiple
from trading_domain.money import quantize_money

from ..db.models import (
    EventCompanyImpact,
    NewsEvent,
    NewsSource,
    RiskEvent,
    TradeCycle,
    User,
)
from ..news_intelligence import event_fingerprint

# (ticker, option_type, entry_cost, exit_value) — exit drives win/loss/breakeven.
_DEMO_TRADES = [
    ("AAPL", "CALL", "235.00", "470.00"),
    ("MSFT", "CALL", "310.00", "120.00"),
    ("NVDA", "PUT", "180.00", "180.10"),
    ("AMD", "CALL", "150.00", "330.00"),
    ("TSLA", "PUT", "420.00", "210.00"),
    ("GOOGL", "CALL", "260.00", "395.00"),
    ("META", "CALL", "300.00", "300.05"),
    ("AMZN", "PUT", "210.00", "95.00"),
    ("INTC", "CALL", "95.00", "180.00"),
    ("CRM", "CALL", "280.00", "140.00"),
]


async def seed_demo_trades(session: AsyncSession, user: User) -> int:
    base = datetime.now(UTC) - timedelta(days=40)
    count = 0
    for i, (ticker, opt, entry, exit_val) in enumerate(_DEMO_TRADES):
        entry_cost = Decimal(entry)
        exit_value = Decimal(exit_val)
        fees = Decimal("1.30")
        initial_risk = quantize_money(entry_cost + Decimal("0.65"))
        realized = quantize_money(exit_value - entry_cost - fees)
        outcome = classify_outcome(realized, initial_risk, Decimal("0.001"))
        opened = base + timedelta(days=i * 3)
        closed = opened + timedelta(days=2)
        strike = Decimal("100") + Decimal(i * 5)
        cycle = TradeCycle(
            user_id=user.id,
            mode="PAPER",
            broker="PAPER_SIMULATOR",
            underlying_symbol=ticker,
            option_symbol=f"{ticker}260717{'C' if opt == 'CALL' else 'P'}{int(strike * 1000):08d}",
            option_type=opt,
            strike_price=strike,
            expiration_date=date(2026, 7, 17),
            dte_at_entry=25,
            initial_quantity=1,
            current_open_quantity=0,
            entry_started_at=opened,
            fully_closed_at=closed,
            total_entry_cost=entry_cost,
            total_exit_value=exit_value,
            fees=fees,
            estimated_slippage=Decimal("3.00"),
            realized_pnl=realized,
            return_percentage=quantize_money(realized / initial_risk),
            initial_risk=initial_risk,
            r_multiple=r_multiple(realized, initial_risk),
            outcome=outcome.value,
            exit_reason="DEMO_PROFIT_TARGET" if outcome == TradeOutcome.WIN else "DEMO_STOP",
            status=TradeCycleStatus.CLOSED.value,
        )
        session.add(cycle)
        count += 1
    await session.flush()
    return count


async def seed_demo_news(session: AsyncSession) -> None:
    now = datetime.now(UTC)
    event = NewsEvent(
        canonical_headline="[DEMO] Federal agency awards multi-year cloud contract",
        summary="DEMO synthetic event for illustration. Not real market data.",
        event_type=EventType.GOVERNMENT_CONTRACT.value,
        event_occurred_at=now - timedelta(days=1),
        first_published_at=now - timedelta(hours=18),
        first_detected_at=now - timedelta(hours=17),
        source_status="VERIFIED",
        verification_status=VerificationStatus.VERIFIED.value,
        credibility_score=Decimal("0.9"),
        event_fingerprint=event_fingerprint(
            tickers=["MSFT"],
            event_type=EventType.GOVERNMENT_CONTRACT.value,
            occurred_on=(now - timedelta(days=1)).date(),
            headline="Federal agency awards multi-year cloud contract",
        ),
    )
    session.add(event)
    await session.flush()
    session.add(
        NewsSource(
            news_event_id=event.id,
            publisher="[DEMO] Government Procurement Database",
            source_url="https://example.gov/demo-award",
            source_type="GOV_CONTRACT_DB",
            source_tier=SourceTier.TIER_1.value,
            is_primary_source=True,
            supports_thesis=True,
            published_at=now - timedelta(hours=18),
            retrieved_at=now - timedelta(hours=17),
        )
    )
    session.add(
        NewsSource(
            news_event_id=event.id,
            publisher="[DEMO] Established Financial News",
            source_url="https://example.com/demo-report",
            source_type="FINANCIAL_NEWS",
            source_tier=SourceTier.TIER_2.value,
            is_primary_source=False,
            supports_thesis=True,
            published_at=now - timedelta(hours=12),
            retrieved_at=now - timedelta(hours=11),
        )
    )
    session.add(
        EventCompanyImpact(
            news_event_id=event.id,
            ticker="MSFT",
            company_name="[DEMO] Microsoft",
            relationship_type=RelationshipType.DIRECT_CONTRACTOR.value,
            direct_beneficiary=True,
            estimated_financial_materiality="MEANINGFUL",
            bullish_score=Decimal("0.7"),
            bearish_score=Decimal("0.1"),
            reasoning_json={"note": "DEMO direct beneficiary of awarded contract"},
        )
    )
    await session.flush()


async def seed_demo_risk_events(session: AsyncSession, user: User) -> None:
    now = datetime.now(UTC)
    session.add(
        RiskEvent(
            user_id=user.id,
            severity=Severity.MEDIUM.value,
            rule_name="STALE_QUOTE",
            description="[DEMO] Rejected an order on a quote older than 15s",
            action_taken="Order blocked",
            context_json={"demo": True},
            created_at=now - timedelta(days=2),
        )
    )
    session.add(
        RiskEvent(
            user_id=user.id,
            severity=Severity.MEDIUM.value,
            rule_name="WIDE_BID_ASK_SPREAD",
            description="[DEMO] Rejected a contract with a 22% bid-ask spread",
            action_taken="Order blocked",
            context_json={"demo": True},
            created_at=now - timedelta(days=1),
        )
    )
    await session.flush()
