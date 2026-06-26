"""Entry point: ``python -m optionpilot.seed.run_seed``.

Ensures baseline rows and loads labelled DEMO data against the configured
database. Idempotent enough for repeated dev runs (skips demo trades if any
closed cycles already exist for the user).
"""

from __future__ import annotations

import asyncio

import structlog
from sqlalchemy import func, select

from ..config import get_settings
from ..db.models import TradeCycle
from ..db.session import get_sessionmaker
from .bootstrap import ensure_baseline
from .demo_data import seed_demo_news, seed_demo_risk_events, seed_demo_trades

log = structlog.get_logger()


async def seed() -> None:
    settings = get_settings()
    sm = get_sessionmaker()
    async with sm() as session:
        user = await ensure_baseline(session, settings)
        existing = await session.execute(
            select(func.count(TradeCycle.id)).where(TradeCycle.user_id == user.id)
        )
        if (existing.scalar() or 0) == 0 and settings.demo_mode:
            n = await seed_demo_trades(session, user)
            await seed_demo_news(session)
            await seed_demo_risk_events(session, user)
            log.info("seeded_demo", trades=n)
        else:
            log.info("seed_skipped", reason="data already present or demo disabled")
        await session.commit()


def main() -> None:
    asyncio.run(seed())


if __name__ == "__main__":
    main()
