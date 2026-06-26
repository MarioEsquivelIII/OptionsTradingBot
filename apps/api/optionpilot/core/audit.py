"""Immutable audit logging with a tamper-evident hash chain (spec §6.18, §20).

Each entry's ``entry_hash`` is computed over its content plus the previous
entry's hash, so any retroactive edit breaks the chain. Entries are append-only
(enforced by both a DB trigger and an ORM guard). Secrets are never recorded.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import AuditEventType, Severity

from ..db.models import AuditLog

# Keys that must never be written into audit detail payloads.
_REDACT_KEYS = {"password", "secret", "token", "api_key", "credential", "signature", "private_key"}


def _redact(detail: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in detail.items():
        if any(bad in key.lower() for bad in _REDACT_KEYS):
            clean[key] = "***redacted***"
        elif isinstance(value, dict):
            clean[key] = _redact(value)
        else:
            clean[key] = value
    return clean


def _entry_hash(previous_hash: str | None, payload: dict[str, Any]) -> str:
    basis = (previous_hash or "") + json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()


async def write_audit_log(
    session: AsyncSession,
    *,
    event_type: AuditEventType,
    action: str,
    user_id: uuid.UUID | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    severity: Severity = Severity.INFO,
    detail: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an audit entry, chaining it to the most recent one."""
    last = (
        await session.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(1))
    ).scalar_one_or_none()
    previous_hash = last.entry_hash if last else None

    created_at = datetime.now(UTC)
    clean_detail = _redact(detail or {})
    payload = {
        "event_type": event_type.value,
        "action": action,
        "user_id": str(user_id) if user_id else None,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "severity": severity.value,
        "detail": clean_detail,
        "created_at": created_at.isoformat(),
    }
    entry = AuditLog(
        created_at=created_at,
        user_id=user_id,
        event_type=event_type.value,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        severity=severity.value,
        detail_json=clean_detail,
        previous_hash=previous_hash,
        entry_hash=_entry_hash(previous_hash, payload),
    )
    session.add(entry)
    await session.flush()
    return entry
