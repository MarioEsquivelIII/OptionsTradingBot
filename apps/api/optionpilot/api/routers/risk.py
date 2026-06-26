from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import kill_switch
from ...db.models import RiskEvent, User
from ..deps import get_current_user, get_session
from ..schemas import KillSwitchRequest
from ..serializers import risk_event_to_dict

router = APIRouter(prefix="/api/v1/risk", tags=["risk"])


@router.get("/kill-switch")
async def kill_switch_status(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    state = await kill_switch.get_or_create_state(session)
    return {
        "active": state.active,
        "blocks_paper": state.blocks_paper,
        "reason": state.reason,
        "activated_by": state.activated_by,
        "activated_at": state.activated_at.isoformat() if state.activated_at else None,
    }


@router.post("/kill-switch")
async def activate_kill_switch(
    body: KillSwitchRequest,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> dict:
    state = await kill_switch.activate(
        session, reason=body.reason, full_shutdown=body.full_shutdown, actor=user.email
    )
    return {"active": state.active, "blocks_paper": state.blocks_paper, "reason": state.reason}


@router.post("/kill-switch/deactivate")
async def deactivate_kill_switch(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    state = await kill_switch.deactivate(session, actor=user.email)
    return {"active": state.active}


@router.get("/events")
async def risk_events(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    rows = await session.execute(select(RiskEvent).order_by(RiskEvent.created_at.desc()).limit(200))
    return {"items": [risk_event_to_dict(e) for e in rows.scalars().all()]}
