from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import AuditEventType, Severity

from ...core.audit import write_audit_log
from ...core.security import create_access_token, verify_password
from ...db.models import User
from ..deps import get_current_user, get_session
from ..schemas import LoginRequest, TokenResponse

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, session: AsyncSession = Depends(get_session)) -> TokenResponse:
    user = (
        await session.execute(select(User).where(User.email == body.email))
    ).scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        await write_audit_log(
            session,
            event_type=AuditEventType.AUTH,
            action="LOGIN_FAILED",
            severity=Severity.MEDIUM,
            detail={"email": body.email},
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    await write_audit_log(
        session, event_type=AuditEventType.AUTH, action="LOGIN", user_id=user.id, detail={}
    )
    token = create_access_token(user.email)
    return TokenResponse(access_token=token, mode=user.current_mode)


@router.get("/me")
async def me(user: User = Depends(get_current_user)) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "timezone": user.timezone,
        "current_mode": user.current_mode,
        "live_trading_enabled": user.live_trading_enabled,
        "automatic_live_trading_enabled": user.automatic_live_trading_enabled,
        "is_admin": user.is_admin,
        "paper_starting_balance": str(user.paper_starting_balance),
    }
