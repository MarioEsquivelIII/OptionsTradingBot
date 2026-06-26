from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ...core.providers import Providers
from ...db.models import Order, TradeCycle, User
from ...services import ExecutionService
from ..deps import get_current_user, get_providers_dep, get_session
from ..loaders import load_full_cycle
from ..schemas import CloseTradeRequest
from ..serializers import cycle_to_dict

router = APIRouter(prefix="/api/v1", tags=["trades"])


@router.get("/trades")
async def list_trades(
    status: str | None = None,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> dict:
    query = (
        select(TradeCycle)
        .where(TradeCycle.user_id == user.id)
        .order_by(TradeCycle.created_at.desc())
    )
    if status:
        query = query.where(TradeCycle.status == status.upper())
    rows = await session.execute(query)
    return {"items": [cycle_to_dict(c) for c in rows.scalars().all()]}


@router.get("/positions")
async def list_positions(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    rows = await session.execute(
        select(TradeCycle).where(
            TradeCycle.user_id == user.id, TradeCycle.current_open_quantity > 0
        )
    )
    return {"items": [cycle_to_dict(c) for c in rows.scalars().all()]}


@router.get("/trades/{cycle_id}")
async def get_trade(
    cycle_id: UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> dict:
    cycle = (
        await session.execute(
            select(TradeCycle)
            .where(TradeCycle.id == cycle_id, TradeCycle.user_id == user.id)
            .options(selectinload(TradeCycle.orders).selectinload(Order.fills))
        )
    ).scalar_one_or_none()
    if cycle is None:
        raise HTTPException(status_code=404, detail="Trade not found")
    return cycle_to_dict(cycle, include_orders=True)


@router.post("/trades/{cycle_id}/close")
async def close_trade(
    cycle_id: UUID,
    body: CloseTradeRequest,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
    providers: Providers = Depends(get_providers_dep),
) -> dict:
    cycle = (
        await session.execute(
            select(TradeCycle).where(TradeCycle.id == cycle_id, TradeCycle.user_id == user.id)
        )
    ).scalar_one_or_none()
    if cycle is None:
        raise HTTPException(status_code=404, detail="Trade not found")
    service = ExecutionService(session, providers)
    result = await service.close_trade(user, cycle, body.quantity, reason=body.reason)
    full = await load_full_cycle(session, result.trade_cycle.id) if result.trade_cycle else None
    return {
        "approved": result.approved,
        "message": result.message,
        "decision": result.decision.to_dict(),
        "trade_cycle": cycle_to_dict(full, include_orders=True) if full else None,
    }
