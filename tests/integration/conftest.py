"""Integration test fixtures.

Runs the full app against an in-memory SQLite database (shared single connection
via StaticPool), so the DB-backed flow is exercised with no external services.
The portable ORM types make the same models that run on Postgres run here too.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import optionpilot.db.session as dbsession
from optionpilot.config import get_settings
from optionpilot.core.providers import reset_providers
from optionpilot.db import audit_guard, models  # noqa: F401
from optionpilot.db.base import Base
from optionpilot.seed.bootstrap import ensure_baseline
from optionpilot.seed.demo_data import seed_demo_news, seed_demo_risk_events, seed_demo_trades


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    # Point the app's global session factory at this test engine.
    sm = async_sessionmaker(eng, expire_on_commit=False, class_=AsyncSession)
    dbsession._engine = eng
    dbsession._sessionmaker = sm
    reset_providers()
    yield eng
    await eng.dispose()
    dbsession._engine = None
    dbsession._sessionmaker = None


@pytest_asyncio.fixture
async def session(engine) -> AsyncIterator[AsyncSession]:
    sm = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with sm() as s:
        yield s


@pytest_asyncio.fixture
async def seeded(engine):
    """Baseline + labelled demo data loaded."""
    sm = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with sm() as s:
        user = await ensure_baseline(s, get_settings())
        await seed_demo_trades(s, user)
        await seed_demo_news(s)
        await seed_demo_risk_events(s, user)
        await s.commit()
    return True


@pytest_asyncio.fixture
async def client(engine) -> AsyncIterator[AsyncClient]:
    from optionpilot.api.main import create_app

    # Ensure a default user exists for local-first auth fallback.
    sm = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with sm() as s:
        await ensure_baseline(s, get_settings())
        await s.commit()

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
