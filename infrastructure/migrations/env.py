"""Alembic environment.

Adds the three package roots to ``sys.path`` so the models import cleanly when
running ``alembic`` from the repository root, and pulls the (synchronous)
database URL from application settings.
"""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# --- make the monorepo packages importable ---
ROOT = Path(__file__).resolve().parents[2]
for sub in ("packages/trading-domain", "packages/risk-engine", "apps/api"):
    sys.path.insert(0, str(ROOT / sub))

from optionpilot.config import get_settings  # noqa: E402
from optionpilot.db.base import Base  # noqa: E402
from optionpilot.db import models  # noqa: E402,F401  (import populates metadata)

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
config.set_main_option(
    "sqlalchemy.url", os.getenv("ALEMBIC_DATABASE_URL", settings.alembic_database_url)
)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, compare_type=True
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
