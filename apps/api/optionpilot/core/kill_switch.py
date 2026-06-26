"""Global kill switch service (spec §2.6).

When active it blocks all new live orders (and all paper orders too if a full
shutdown was chosen), emits a high-severity audit + risk event, and requires
explicit reactivation. It never reactivates itself.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import AuditEventType, RiskRule, Severity

from ..db.models import KillSwitchState, RiskEvent
from .audit import write_audit_log


async def get_or_create_state(session: AsyncSession) -> KillSwitchState:
    state = (await session.execute(select(KillSwitchState).limit(1))).scalar_one_or_none()
    if state is None:
        state = KillSwitchState(active=False, blocks_paper=False)
        session.add(state)
        await session.flush()
    return state


async def is_active(session: AsyncSession) -> bool:
    state = await get_or_create_state(session)
    return state.active


async def activate(
    session: AsyncSession, *, reason: str, full_shutdown: bool, actor: str
) -> KillSwitchState:
    state = await get_or_create_state(session)
    state.active = True
    state.blocks_paper = full_shutdown
    state.reason = reason
    state.activated_by = actor
    state.activated_at = datetime.now(UTC)
    state.deactivated_at = None

    session.add(
        RiskEvent(
            severity=Severity.CRITICAL.value,
            rule_name=RiskRule.GLOBAL_KILL_SWITCH.value,
            description=f"Kill switch ACTIVATED ({'full shutdown' if full_shutdown else 'live-only'})",  # noqa: E501
            action_taken="Blocked new orders",
            context_json={"reason": reason, "full_shutdown": full_shutdown},
        )
    )
    await write_audit_log(
        session,
        event_type=AuditEventType.KILL_SWITCH,
        action="ACTIVATE",
        severity=Severity.CRITICAL,
        detail={"reason": reason, "full_shutdown": full_shutdown, "actor": actor},
    )
    await session.flush()
    return state


async def deactivate(session: AsyncSession, *, actor: str) -> KillSwitchState:
    """Explicit reactivation only — the switch never re-enables trading itself."""
    state = await get_or_create_state(session)
    state.active = False
    state.blocks_paper = False
    state.deactivated_at = datetime.now(UTC)
    await write_audit_log(
        session,
        event_type=AuditEventType.KILL_SWITCH,
        action="DEACTIVATE",
        severity=Severity.HIGH,
        detail={"actor": actor},
    )
    await session.flush()
    return state
