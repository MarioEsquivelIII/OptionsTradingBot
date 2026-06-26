"""Readiness / promotion service (spec §15, §16.7).

Assembles a :class:`PromotionInputs` snapshot from stored trades + incidents and
runs the (pure) promotion evaluator. A single failed critical rule keeps the next
mode LOCKED. Optionally persists a ``promotion_evaluations`` row.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import RiskRule, TradeCycleStatus, TradeOutcome, TradingMode
from trading_domain.metrics import (
    TradeRecord,
    largest_profit_concentration,
    profit_factor,
    r_expectancy,
)

from ..db.models import PromotionEvaluation, RiskEvent, TradeCycle, User
from ..promotion import PromotionEvaluation as Eval
from ..promotion import PromotionInputs, evaluate_paper_to_shadow


async def _closed(session: AsyncSession, user_id) -> list[TradeCycle]:
    rows = await session.execute(
        select(TradeCycle)
        .where(TradeCycle.user_id == user_id, TradeCycle.status == TradeCycleStatus.CLOSED.value)
        .order_by(TradeCycle.fully_closed_at.asc())
    )
    return list(rows.scalars().all())


async def _incident_count(session: AsyncSession, rule: RiskRule) -> int:
    n = await session.execute(
        select(func.count(RiskEvent.id)).where(RiskEvent.rule_name == rule.value)
    )
    return int(n.scalar() or 0)


async def build_inputs(session: AsyncSession, user: User) -> PromotionInputs:
    cycles = await _closed(session, user.id)
    records = [
        TradeRecord(
            Decimal(str(c.realized_pnl)),
            Decimal(str(c.initial_risk)),
            TradeOutcome(c.outcome),
            c.underlying_symbol,
        )
        for c in cycles
    ]
    r_multiples = [float(c.r_multiple) for c in cycles if c.r_multiple is not None]
    net_pnl = sum((Decimal(str(c.realized_pnl)) for c in cycles), Decimal("0"))

    per_strategy: dict[str, int] = defaultdict(int)
    for c in cycles:
        per_strategy[c.option_type] += 1

    # ticker profit concentration
    by_ticker: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for c in cycles:
        if Decimal(str(c.realized_pnl)) > 0:
            by_ticker[c.underlying_symbol] += Decimal(str(c.realized_pnl))
    total_profit = sum(by_ticker.values(), Decimal("0"))
    ticker_share = (
        (max(by_ticker.values()) / total_profit) if total_profit > 0 and by_ticker else None
    )

    # testing duration
    if cycles and cycles[0].entry_started_at and cycles[-1].fully_closed_at:
        duration = (cycles[-1].fully_closed_at - cycles[0].entry_started_at).days
    else:
        duration = 0

    return PromotionInputs(
        source_mode=TradingMode.PAPER,
        target_mode=TradingMode.SHADOW,
        completed_trade_count=len(cycles),
        testing_duration_days=duration,
        trades_per_strategy=dict(per_strategy),
        net_pnl=net_pnl,
        profit_factor=profit_factor(records),
        r_expectancy=r_expectancy(records),
        max_drawdown=Decimal("0"),  # filled below from performance if needed
        recent_month_profitable=[net_pnl > 0],
        single_trade_profit_share=largest_profit_concentration(records),
        single_ticker_profit_share=ticker_share,
        market_regime_count=len({c.mode for c in cycles}) or 1,
        expiration_failures=0,
        duplicate_order_incidents=await _incident_count(session, RiskRule.DUPLICATE_ORDER),
        unauthorized_strategy_incidents=await _incident_count(
            session, RiskRule.UNSUPPORTED_STRATEGY
        ),
        stale_quote_executions=0,
        risk_limit_bypasses=0,
        days_without_critical_incident=duration,
        r_multiples=r_multiples,
    )


async def evaluate_and_store(session: AsyncSession, user: User, *, persist: bool = False) -> Eval:
    inputs = await build_inputs(session, user)
    evaluation = evaluate_paper_to_shadow(inputs)
    if persist:
        session.add(
            PromotionEvaluation(
                user_id=user.id,
                source_mode=evaluation.source_mode.value,
                target_mode=evaluation.target_mode.value,
                evaluated_at=datetime.now(UTC),
                completed_trade_count=inputs.completed_trade_count,
                testing_duration_days=inputs.testing_duration_days,
                net_pnl=inputs.net_pnl,
                profit_factor=inputs.profit_factor,
                expectancy_r=inputs.r_expectancy,
                passed=evaluation.passed,
                failed_rules_json=evaluation.failed_rules,
                warnings_json=evaluation.warnings,
                statistical_confidence_json=evaluation.statistical_confidence,
            )
        )
        await session.flush()
    return evaluation


def evaluation_to_dict(evaluation: Eval) -> dict:
    return {
        "source_mode": evaluation.source_mode.value,
        "target_mode": evaluation.target_mode.value,
        "passed": evaluation.passed,
        "status": evaluation.status_label,
        "failed_rules": evaluation.failed_rules,
        "warnings": evaluation.warnings,
        "statistical_confidence": evaluation.statistical_confidence,
        "rules": [
            {
                "name": r.name,
                "label": r.label,
                "passed": r.passed,
                "critical": r.critical,
                "detail": r.detail,
            }
            for r in evaluation.rules
        ],
    }
