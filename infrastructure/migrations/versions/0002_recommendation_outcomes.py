"""recommendation_outcomes (learning dataset)

Revision ID: 0002_recommendation_outcomes
Revises: 0001_initial
Create Date: 2026-06-24

Adds the ``recommendation_outcomes`` table — the shadow/labelled dataset used to
track how every actionable opportunity (traded or not) actually played out, so an
explainable model can later learn from it. Created from the ORM metadata to stay
in lockstep with the model (same approach as 0001).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002_recommendation_outcomes"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Importing the model loads models.py, registering it on Base.metadata; we then
    # create just this one table (its FKs reference tables that already exist).
    from optionpilot.db.models import RecommendationOutcome

    RecommendationOutcome.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    from optionpilot.db.models import RecommendationOutcome

    RecommendationOutcome.__table__.drop(bind=op.get_bind(), checkfirst=True)
