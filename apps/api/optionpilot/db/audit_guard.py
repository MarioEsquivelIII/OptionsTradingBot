"""Application-level append-only guard for ``audit_logs`` (spec §6.18).

This complements the database trigger installed by the initial migration. The
session-level ``before_flush`` listener raises if any code attempts to UPDATE or
DELETE an :class:`AuditLog`, so the invariant holds even on backends without the
trigger (e.g. SQLite in tests). Defense in depth: normal application operations
can never mutate or delete audit records.
"""

from __future__ import annotations

from sqlalchemy import event
from sqlalchemy.orm import Session

from .models import AuditLog


class AuditLogImmutableError(RuntimeError):
    """Raised on any attempt to modify or delete an audit log entry."""


@event.listens_for(Session, "before_flush")
def _block_audit_mutations(session: Session, flush_context: object, instances: object) -> None:
    for obj in session.dirty:
        if isinstance(obj, AuditLog) and session.is_modified(obj, include_collections=False):
            raise AuditLogImmutableError("audit_logs entries are append-only and cannot be updated")
    for obj in session.deleted:
        if isinstance(obj, AuditLog):
            raise AuditLogImmutableError("audit_logs entries are append-only and cannot be deleted")
