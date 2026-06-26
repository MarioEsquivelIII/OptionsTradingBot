from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import TradeCycleStatus
from trading_domain.metrics import drawdown
from trading_domain.money import quantize_money

from ...db.models import TradeCycle, User
from ...services import performance_summary
from ..deps import get_current_user, get_session

router = APIRouter(prefix="/api/v1/performance", tags=["performance"])


@router.get("/summary")
async def summary(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    return await performance_summary(session, user)


@router.get("/equity")
async def equity(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    data = await performance_summary(session, user)
    return {"equity_curve": data["equity_curve"]}


@router.get("/drawdown")
async def drawdown_curve(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    from decimal import Decimal

    rows = await session.execute(
        select(TradeCycle)
        .where(TradeCycle.user_id == user.id, TradeCycle.status == TradeCycleStatus.CLOSED.value)
        .order_by(TradeCycle.fully_closed_at.asc())
    )
    cycles = rows.scalars().all()
    starting = Decimal(str(user.paper_starting_balance))
    equity_values = [starting]
    running = starting
    points = []
    peak = starting
    for c in cycles:
        running = quantize_money(running + Decimal(str(c.realized_pnl)))
        equity_values.append(running)
        peak = max(peak, running)
        dd = (running - peak) / peak if peak > 0 else Decimal("0")
        points.append(
            {
                "label": c.fully_closed_at.isoformat() if c.fully_closed_at else "",
                "drawdown": str(quantize_money(dd)),
            }
        )
    result = drawdown(equity_values)
    return {
        "max_drawdown": str(result.max_drawdown),
        "current_drawdown": str(result.current_drawdown),
        "points": points,
    }


@router.get("/opportunity-feedback")
async def opportunity_feedback(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    """How every scanned opportunity actually played out, bucketed by catalyst band.

    This is the learning feedback view: for each conviction band it shows the
    directional hit-rate and average move IN the predicted direction (a positive
    number means the thesis was right). It includes opportunities the bot did NOT
    trade (hypothetical), which is how the dataset grows fast enough to be useful.
    Samples are small and noisy early on, so this informs the bar — it does not
    auto-change it.
    """
    from decimal import Decimal

    from ...db.models import RecommendationOutcome

    rows = (
        (await session.execute(select(RecommendationOutcome).where(
            RecommendationOutcome.user_id == user.id
        ))).scalars().all()
    )
    bands = [("<75", 0, 75), ("75-84", 75, 85), ("85-89", 85, 90), ("90-100", 90, 101)]
    out = []
    for name, lo, hi in bands:
        items = [o for o in rows if lo <= (o.catalyst_score or 0) < hi]
        evaluated = [o for o in items if o.direction_correct is not None]
        correct = sum(1 for o in evaluated if o.direction_correct)
        avg_dir = (
            sum((o.directional_return_pct or Decimal("0")) for o in evaluated) / len(evaluated)
            if evaluated
            else None
        )
        out.append(
            {
                "band": name,
                "opportunities": len(items),
                "traded": sum(1 for o in items if o.was_traded),
                "evaluated": len(evaluated),
                "settled": sum(1 for o in items if o.status == "SETTLED"),
                "direction_hit_rate": (correct / len(evaluated)) if evaluated else None,
                "avg_directional_return": (
                    str(quantize_money(avg_dir)) if avg_dir is not None else None
                ),
            }
        )
    return {
        "bands": out,
        "total_opportunities": len(rows),
        "total_evaluated": sum(b["evaluated"] for b in out),
        "note": (
            "Directional outcome = did the underlying move the predicted way over the "
            "horizon (hypothetical for opportunities the bot didn't trade). Small samples "
            "are noisy; this informs the catalyst bar but never auto-changes it."
        ),
    }


@router.get("/calibration")
async def calibration(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    """Confidence calibration buckets (spec §16.4).

    Confidence is NOT used for position sizing until calibration is demonstrated.
    """
    from decimal import Decimal

    from ...db.models import TradeRecommendation, TradeSignal

    buckets = {
        "50-59": {"low": 0.5, "high": 0.6},
        "60-69": {"low": 0.6, "high": 0.7},
        "70-79": {"low": 0.7, "high": 0.8},
        "80-89": {"low": 0.8, "high": 0.9},
        "90-100": {"low": 0.9, "high": 1.01},
    }
    rows = await session.execute(
        select(TradeCycle, TradeRecommendation, TradeSignal)
        .join(TradeRecommendation, TradeCycle.recommendation_id == TradeRecommendation.id)
        .join(TradeSignal, TradeRecommendation.signal_id == TradeSignal.id)
        .where(TradeCycle.user_id == user.id, TradeCycle.status == TradeCycleStatus.CLOSED.value)
    )
    data = {k: {"trades": 0, "wins": 0, "total_pnl": Decimal("0")} for k in buckets}
    for cycle, _rec, signal in rows.all():
        conf = float(signal.confidence or 0)
        for name, rng in buckets.items():
            if rng["low"] <= conf < rng["high"]:
                data[name]["trades"] += 1
                if cycle.outcome == "WIN":
                    data[name]["wins"] += 1
                data[name]["total_pnl"] += Decimal(str(cycle.realized_pnl))
                break
    return {
        "buckets": [
            {
                "range": name,
                "trades": v["trades"],
                "win_rate": (v["wins"] / v["trades"]) if v["trades"] else None,
                "total_pnl": str(v["total_pnl"]),
            }
            for name, v in data.items()
        ],
        "note": "Confidence is not used for position sizing until calibration is demonstrated.",
    }
