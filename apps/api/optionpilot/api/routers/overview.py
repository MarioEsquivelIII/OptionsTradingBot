from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ...config import get_settings
from ...core import kill_switch
from ...core.providers import Providers
from ...db.models import User
from ...services import compute_equity, evaluate_and_store, performance_summary
from ..deps import get_current_user, get_providers_dep, get_session

router = APIRouter(prefix="/api/v1/overview", tags=["overview"])


async def _scan_schedule(settings) -> dict:
    """Read the scanner's last/next run time (published to Redis by the worker)."""
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(settings.redis_url, decode_responses=True)
        nxt = await client.get("optionpilot:scan:next_run_at")
        last = await client.get("optionpilot:scan:last_run_at")
        await client.aclose()
        return {"next_scan_at": nxt, "last_scan_at": last}
    except Exception:
        return {"next_scan_at": None, "last_scan_at": None}


@router.get("")
async def overview(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
    providers: Providers = Depends(get_providers_dep),
) -> dict:
    settings = get_settings()
    perf = await performance_summary(session, user)
    equity, unrealized = await compute_equity(session, user, providers)
    ks = await kill_switch.get_or_create_state(session)
    readiness = await evaluate_and_store(session, user, persist=False)

    profile = None
    if user.risk_profile_id:
        from ...db.models import RiskProfile

        profile = await session.get(RiskProfile, user.risk_profile_id)
    daily_cap_pct = float(profile.max_daily_loss_pct) if profile else 0.02
    weekly_cap_pct = float(profile.max_weekly_loss_pct) if profile else 0.04

    return {
        "mode": user.current_mode,
        "live_trading_enabled": settings.live_trading_enabled,
        "automatic_live_trading_enabled": settings.automatic_live_trading_enabled,
        "live_execution_possible": settings.live_execution_possible,
        "demo_mode": settings.demo_mode,
        "paper_balance": str(equity),
        "starting_balance": str(user.paper_starting_balance),
        "unrealized_pnl": str(unrealized),
        "net_pnl": perf["net_pnl"],
        "total_return": perf["total_return"],
        "completed_trades": perf["completed_trades"],
        "open_trades": perf["open_trades"],
        "win_rate": perf["win_rate"],
        "loss_rate": (
            str(round(1 - float(perf["win_rate"]), 4)) if perf["win_rate"] is not None else None
        ),
        "breakeven_rate": perf["breakeven_rate"],
        "profit_factor": perf["profit_factor"],
        "r_expectancy": perf["r_expectancy"],
        "max_drawdown": perf["max_drawdown"],
        "current_drawdown": perf["current_drawdown"],
        "current_streak": perf["current_streak"],
        "daily_risk_limit_pct": daily_cap_pct,
        "weekly_risk_limit_pct": weekly_cap_pct,
        "kill_switch": {"active": ks.active, "blocks_paper": ks.blocks_paper, "reason": ks.reason},
        "promotion_status": readiness.status_label,
        "promotion_failed_rules": readiness.failed_rules,
        "scan_interval_minutes": settings.scan_interval_minutes,
        **(await _scan_schedule(settings)),
    }
