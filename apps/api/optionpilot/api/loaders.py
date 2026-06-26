"""Query helpers that eagerly load relationships.

Async SQLAlchemy forbids lazy relationship access outside an awaited context
(it would attempt IO during serialization). These loaders pull the full object
graph in one awaited query so serializers never trigger lazy IO.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..db.models import Order, TradeCycle


async def load_full_cycle(session: AsyncSession, cycle_id: UUID) -> TradeCycle | None:
    """Load a trade cycle with its orders and each order's fills eagerly."""
    result = await session.execute(
        select(TradeCycle)
        .where(TradeCycle.id == cycle_id)
        .options(selectinload(TradeCycle.orders).selectinload(Order.fills))
    )
    return result.scalar_one_or_none()
