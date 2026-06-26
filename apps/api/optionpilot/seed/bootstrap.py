"""Idempotent bootstrap: ensure the baseline rows exist.

Creates (if missing) the default risk profile, the single local user, the v1
strategies (LONG_CALL/LONG_PUT), the baseline CHAMPION model version, and the
singleton kill-switch row. Safe to run repeatedly (startup + seed).
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import ModelStatus, StrategyType

from ..config import Settings
from ..core.security import hash_password
from ..db.models import KillSwitchState, ModelVersion, RiskProfile, Strategy, User
from ..signal_engine import BASELINE_MODEL_NAME, BASELINE_MODEL_VERSION


async def ensure_baseline(session: AsyncSession, settings: Settings) -> User:
    # Risk profile
    profile = (await session.execute(select(RiskProfile).limit(1))).scalar_one_or_none()
    if profile is None:
        profile = RiskProfile(name="Default Paper Profile", mode="PAPER")
        session.add(profile)
        await session.flush()

    # Default user
    user = (
        await session.execute(select(User).where(User.email == settings.default_user_email))
    ).scalar_one_or_none()
    if user is None:
        user = User(
            email=settings.default_user_email,
            display_name=settings.default_user_display_name,
            timezone=settings.default_user_timezone,
            password_hash=hash_password(settings.default_user_password),
            is_admin=True,
            paper_starting_balance=settings.paper_starting_balance,
            current_mode="PAPER",
            live_trading_enabled=False,
            automatic_live_trading_enabled=False,
            risk_profile_id=profile.id,
        )
        session.add(user)
        await session.flush()

    # Strategies (v1 only)
    existing = {s.strategy_type for s in (await session.execute(select(Strategy))).scalars().all()}
    for st, name in [
        (StrategyType.LONG_CALL, "Long Call (buy to open)"),
        (StrategyType.LONG_PUT, "Long Put (buy to open)"),
    ]:
        if st.value not in existing:
            session.add(
                Strategy(
                    name=name,
                    description="Defined-risk long option. Version-one strategy.",
                    strategy_type=st.value,
                    enabled_for_paper=True,
                    enabled_for_live=False,
                )
            )

    # Baseline CHAMPION model
    model = (
        await session.execute(
            select(ModelVersion).where(ModelVersion.status == ModelStatus.CHAMPION.value).limit(1)
        )
    ).scalar_one_or_none()
    if model is None:
        session.add(
            ModelVersion(
                model_name=BASELINE_MODEL_NAME,
                semantic_version=BASELINE_MODEL_VERSION,
                status=ModelStatus.CHAMPION.value,
                features_json={
                    "features": ["return_5d", "return_20d", "price_vs_sma20", "rsi_14", "return_1d"]
                },
                hyperparameters_json={"type": "explainable-linear"},
                metrics_json={"note": "transparent baseline; not a profitability claim"},
                promoted_at=datetime.now(UTC),
            )
        )

    # Kill switch singleton
    ks = (await session.execute(select(KillSwitchState).limit(1))).scalar_one_or_none()
    if ks is None:
        session.add(KillSwitchState(active=False, blocks_paper=False))

    await session.flush()
    return user
