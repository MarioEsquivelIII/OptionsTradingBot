"""FastAPI dependencies: DB session, providers, current user.

Single-user local-first auth: a valid bearer token resolves to its user. When no
valid token is present AND the app is not running in production, requests resolve
to the seeded default user so the local dashboard is usable without a login step.
In production a valid token is required. Per-user scoping is always applied in
queries, keeping the schema multi-user ready.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..core.providers import Providers, get_providers
from ..core.security import decode_access_token
from ..db.models import User
from ..db.session import get_sessionmaker


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    sm = get_sessionmaker()
    async with sm() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def get_providers_dep() -> Providers:
    return get_providers()


async def _default_user(session: AsyncSession) -> User | None:
    return (
        await session.execute(select(User).order_by(User.created_at.asc()).limit(1))
    ).scalar_one_or_none()


async def get_current_user(
    session: AsyncSession = Depends(get_session),
    authorization: str | None = Header(default=None),
) -> User:
    settings = get_settings()
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:]

    if token:
        payload = decode_access_token(token)
        if payload and payload.get("sub"):
            user = (
                await session.execute(select(User).where(User.email == payload["sub"]))
            ).scalar_one_or_none()
            if user:
                return user

    if not settings.is_production:
        user = await _default_user(session)
        if user:
            return user

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required"
        )
    return user
