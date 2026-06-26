from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ...config import get_settings
from ..deps import get_session

router = APIRouter(tags=["system"])


@router.get("/healthz")
async def healthz() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "app": settings.app_name,
        "env": settings.optionpilot_env,
        "live_trading_enabled": settings.live_trading_enabled,
        "automatic_live_trading_enabled": settings.automatic_live_trading_enabled,
        "live_execution_possible": settings.live_execution_possible,
        "market_data_provider": settings.market_data_provider,
        "demo_mode": settings.demo_mode,
    }


@router.get("/healthz/db")
async def healthz_db(session: AsyncSession = Depends(get_session)) -> dict:
    await session.execute(text("SELECT 1"))
    return {"status": "ok", "database": "reachable"}
