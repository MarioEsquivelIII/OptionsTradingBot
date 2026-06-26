from __future__ import annotations

from . import (
    audit,
    auth,
    health,
    ideas,
    models,
    opportunities,
    overview,
    performance,
    readiness,
    risk,
    trades,
)

ALL_ROUTERS = [
    health.router,
    auth.router,
    overview.router,
    ideas.router,
    opportunities.router,
    trades.router,
    performance.router,
    readiness.router,
    risk.router,
    audit.router,
    models.router,
]

__all__ = ["ALL_ROUTERS"]
