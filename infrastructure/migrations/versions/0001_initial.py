"""initial schema + append-only audit log

Revision ID: 0001_initial
Revises:
Create Date: 2026-06-22

Creates every table from the ORM metadata (so the migration stays in lockstep
with the models) and installs a trigger that makes ``audit_logs`` append-only:
UPDATE and DELETE are rejected at the database level (spec §6.18).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


AUDIT_GUARD = """
CREATE OR REPLACE FUNCTION optionpilot_block_audit_mutation()
RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs is append-only: % is not permitted', TG_OP;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_audit_logs_no_update
    BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION optionpilot_block_audit_mutation();
"""


def upgrade() -> None:
    # Imported here (not at module top) so listing revisions never requires the
    # app package on sys.path; env.py has added it by the time upgrade() runs.
    from optionpilot.db import models  # noqa: F401  (populates metadata)
    from optionpilot.db.base import Base

    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    op.execute(AUDIT_GUARD)


def downgrade() -> None:
    from optionpilot.db import models  # noqa: F401
    from optionpilot.db.base import Base

    bind = op.get_bind()
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_update ON audit_logs;")
    op.execute("DROP FUNCTION IF EXISTS optionpilot_block_audit_mutation();")
    Base.metadata.drop_all(bind=bind)
