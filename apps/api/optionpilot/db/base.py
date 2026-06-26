"""SQLAlchemy declarative base + common mixins.

Conventions (spec §6, §28): UUID primary keys, tz-aware ``created_at`` /
``updated_at``, ``Numeric`` for money (never float). Enums are stored as their
string values for migration simplicity and forward-compatibility.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, MetaData, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

#: Portable UUID column: native ``uuid`` on PostgreSQL, ``CHAR(32)`` elsewhere
#: (so the same models run on Postgres in production and SQLite in fast tests).
GUID = Uuid(as_uuid=True)

#: Portable JSON: ``JSONB`` on PostgreSQL, generic ``JSON`` elsewhere.
JSONType = JSON().with_variant(JSONB, "postgresql")

# Stable naming convention so Alembic autogenerate produces deterministic names.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UUIDMixin:
    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
