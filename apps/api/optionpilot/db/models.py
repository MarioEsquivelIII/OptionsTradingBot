"""SQLAlchemy ORM models for OptionPilot (spec §6).

Enums are stored as their string values (``String(40)``); validation lives in the
Pydantic/domain layer. Money columns use ``Numeric`` (never float). Every signal
and trade references the exact ``model_version`` responsible for it (spec §6.6).

Tables:
  users, risk_profiles, broker_connections, watchlists, watchlist_items,
  user_ideas, strategies, model_versions, news_events, news_sources,
  event_company_impacts, trade_signals, trade_recommendations, trade_cycles,
  orders, fills, daily_account_snapshots, promotion_evaluations, risk_events,
  audit_logs, kill_switch_state.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import GUID, Base, JSONType, TimestampMixin, UUIDMixin

MONEY = Numeric(20, 4)
RATIO = Numeric(12, 6)


# --------------------------------------------------------------------------- #
# Users, risk profiles, brokers
# --------------------------------------------------------------------------- #
class User(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="America/New_York")
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    paper_starting_balance: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("100000"))
    current_mode: Mapped[str] = mapped_column(String(40), default="PAPER")
    live_trading_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    automatic_live_trading_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    risk_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, ForeignKey("risk_profiles.id"), nullable=True
    )


class RiskProfile(UUIDMixin, TimestampMixin, Base):
    """Backs ``users.risk_profile_id`` with the configurable limits from §13."""

    __tablename__ = "risk_profiles"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    mode: Mapped[str] = mapped_column(String(40), default="PAPER")
    max_risk_per_trade_pct: Mapped[Decimal] = mapped_column(RATIO, default=Decimal("0.02"))
    max_daily_loss_pct: Mapped[Decimal] = mapped_column(RATIO, default=Decimal("0.02"))
    max_weekly_loss_pct: Mapped[Decimal] = mapped_column(RATIO, default=Decimal("0.04"))
    max_drawdown_pct: Mapped[Decimal] = mapped_column(RATIO, default=Decimal("0.10"))
    max_open_positions: Mapped[int] = mapped_column(Integer, default=5)
    max_positions_per_ticker: Mapped[int] = mapped_column(Integer, default=1)
    max_trades_per_day: Mapped[int] = mapped_column(Integer, default=10)
    min_dte: Mapped[int] = mapped_column(Integer, default=7)
    max_dte: Mapped[int] = mapped_column(Integer, default=45)
    min_delta: Mapped[Decimal] = mapped_column(RATIO, default=Decimal("0.35"))
    max_delta: Mapped[Decimal] = mapped_column(RATIO, default=Decimal("0.70"))
    max_bid_ask_spread_pct: Mapped[Decimal] = mapped_column(RATIO, default=Decimal("0.15"))
    min_open_interest: Mapped[int] = mapped_column(Integer, default=100)
    min_volume: Mapped[int] = mapped_column(Integer, default=10)


class BrokerConnection(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "broker_connections"

    user_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("users.id"))
    broker_name: Mapped[str] = mapped_column(String(40), nullable=False)
    environment: Mapped[str] = mapped_column(String(20), default="PAPER")
    status: Mapped[str] = mapped_column(String(40), default="DISCONNECTED")
    permissions_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    # NEVER store the secret itself — only a reference into a secrets backend.
    encrypted_credentials_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# --------------------------------------------------------------------------- #
# Watchlists & ideas
# --------------------------------------------------------------------------- #
class Watchlist(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "watchlists"

    user_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    items: Mapped[list[WatchlistItem]] = relationship(
        back_populates="watchlist", cascade="all, delete-orphan"
    )


class WatchlistItem(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "watchlist_items"

    watchlist_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("watchlists.id"))
    ticker: Mapped[str] = mapped_column(String(16), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    user_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    maximum_risk_override: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    watchlist: Mapped[Watchlist] = relationship(back_populates="items")


class UserIdea(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "user_ideas"

    user_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("users.id"))
    ticker: Mapped[str] = mapped_column(String(16), nullable=False)
    user_thesis: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_direction: Mapped[str] = mapped_column(String(20), default="AI_DECIDES")
    allowed_strategy_types: Mapped[list] = mapped_column(JSONType, default=list)
    maximum_risk: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    analysis_status: Mapped[str] = mapped_column(String(20), default="SUBMITTED")
    linked_recommendation_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)


class Strategy(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "strategies"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    strategy_type: Mapped[str] = mapped_column(String(40), nullable=False)
    enabled_for_paper: Mapped[bool] = mapped_column(Boolean, default=True)
    enabled_for_live: Mapped[bool] = mapped_column(Boolean, default=False)
    minimum_dte: Mapped[int] = mapped_column(Integer, default=7)
    maximum_dte: Mapped[int] = mapped_column(Integer, default=45)
    minimum_delta: Mapped[Decimal] = mapped_column(RATIO, default=Decimal("0.35"))
    maximum_delta: Mapped[Decimal] = mapped_column(RATIO, default=Decimal("0.70"))
    maximum_bid_ask_spread_percentage: Mapped[Decimal] = mapped_column(
        RATIO, default=Decimal("0.15")
    )
    minimum_open_interest: Mapped[int] = mapped_column(Integer, default=100)
    minimum_volume: Mapped[int] = mapped_column(Integer, default=10)
    maximum_risk_percentage: Mapped[Decimal] = mapped_column(RATIO, default=Decimal("0.02"))
    configuration_json: Mapped[dict] = mapped_column(JSONType, default=dict)


class ModelVersion(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "model_versions"

    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    semantic_version: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="TRAINING")
    training_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    training_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    validation_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    validation_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    features_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    hyperparameters_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    metrics_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    artifact_location: Mapped[str | None] = mapped_column(String(512), nullable=True)
    data_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    code_commit_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (UniqueConstraint("model_name", "semantic_version"),)


# --------------------------------------------------------------------------- #
# News intelligence
# --------------------------------------------------------------------------- #
class NewsEvent(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "news_events"

    canonical_headline: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_type: Mapped[str] = mapped_column(String(40), default="OTHER")
    event_occurred_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    first_published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    first_detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_status: Mapped[str] = mapped_column(String(40), default="UNVERIFIED")
    credibility_score: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(20), default="UNVERIFIED")
    event_fingerprint: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    sources: Mapped[list[NewsSource]] = relationship(
        back_populates="event", cascade="all, delete-orphan"
    )
    impacts: Mapped[list[EventCompanyImpact]] = relationship(
        back_populates="event", cascade="all, delete-orphan"
    )


class NewsSource(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "news_sources"

    news_event_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("news_events.id"))
    publisher: Mapped[str] = mapped_column(String(255), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    source_type: Mapped[str] = mapped_column(String(40), default="OTHER")
    source_tier: Mapped[str] = mapped_column(String(20), default="TIER_4")
    is_primary_source: Mapped[bool] = mapped_column(Boolean, default=False)
    supports_thesis: Mapped[bool] = mapped_column(Boolean, default=True)
    contradicts_thesis: Mapped[bool] = mapped_column(Boolean, default=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    extraction_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    event: Mapped[NewsEvent] = relationship(back_populates="sources")


class EventCompanyImpact(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "event_company_impacts"

    news_event_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("news_events.id"))
    ticker: Mapped[str] = mapped_column(String(16), nullable=False)
    company_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    relationship_type: Mapped[str] = mapped_column(String(40), default="OTHER")
    direct_beneficiary: Mapped[bool] = mapped_column(Boolean, default=False)
    estimated_financial_materiality: Mapped[str | None] = mapped_column(String(40), nullable=True)
    bullish_score: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    bearish_score: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    reasoning_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    event: Mapped[NewsEvent] = relationship(back_populates="impacts")


# --------------------------------------------------------------------------- #
# Signals, recommendations, trades
# --------------------------------------------------------------------------- #
class TradeSignal(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "trade_signals"

    user_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("users.id"))
    strategy_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, ForeignKey("strategies.id"), nullable=True
    )
    model_version_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("model_versions.id"))
    source_type: Mapped[str] = mapped_column(String(20), default="USER_IDEA")
    user_idea_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    news_event_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    ticker: Mapped[str] = mapped_column(String(16), nullable=False)
    direction: Mapped[str] = mapped_column(String(20), nullable=False)
    confidence: Mapped[Decimal] = mapped_column(RATIO, default=Decimal("0"))
    expected_move_percentage: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    expected_time_horizon_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    market_regime: Mapped[str | None] = mapped_column(String(40), nullable=True)
    thesis_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    contradictory_evidence_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    underlying_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    implied_volatility: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TradeRecommendation(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "trade_recommendations"

    signal_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("trade_signals.id"))
    recommended_action: Mapped[str] = mapped_column(String(30), nullable=False)
    option_type: Mapped[str | None] = mapped_column(String(10), nullable=True)
    suggested_expiration: Mapped[date | None] = mapped_column(Date, nullable=True)
    suggested_strike: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    contract_symbol: Mapped[str | None] = mapped_column(String(40), nullable=True)
    suggested_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    maximum_entry_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    estimated_maximum_loss: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    catalyst_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evidence_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    materiality_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    directional_clarity_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    freshness_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    options_quality_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model_agreement_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="PROPOSED")
    rejection_reasons_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecommendationOutcome(UUIDMixin, TimestampMixin, Base):
    """Shadow outcome of an opportunity — the learning dataset.

    For every actionable recommendation the scanner produces (traded OR not) we
    record the entry reference + features here; a periodic job then re-prices the
    underlying and records how the predicted direction actually played out. This
    accumulates the labelled data a future explainable model trains on. It is
    analytics-only and never affects live trading decisions.
    """

    __tablename__ = "recommendation_outcomes"

    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("trade_recommendations.id"), unique=True, nullable=False
    )
    signal_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("trade_signals.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("users.id"))
    ticker: Mapped[str] = mapped_column(String(16), nullable=False)
    # --- features (denormalised so the dataset is a flat, self-contained table) ---
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    direction: Mapped[str] = mapped_column(String(20), nullable=False)
    catalyst_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    expected_move_pct: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    was_traded: Mapped[bool] = mapped_column(Boolean, default=False)
    contract_symbol: Mapped[str | None] = mapped_column(String(40), nullable=True)
    expiration_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # --- entry reference ---
    entry_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    horizon_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    entry_underlying_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    entry_option_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    # --- realised outcome (the label), filled in by the evaluation job ---
    latest_underlying_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    underlying_return_pct: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    directional_return_pct: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    direction_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="OPEN")  # OPEN | SETTLED
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TradeCycle(UUIDMixin, TimestampMixin, Base):
    """One complete position lifecycle = one trade (spec §5)."""

    __tablename__ = "trade_cycles"

    user_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("users.id"))
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, ForeignKey("trade_recommendations.id"), nullable=True
    )
    strategy_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, ForeignKey("strategies.id"), nullable=True
    )
    model_version_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, ForeignKey("model_versions.id"), nullable=True
    )
    mode: Mapped[str] = mapped_column(String(40), default="PAPER")
    broker: Mapped[str] = mapped_column(String(40), default="PAPER_SIMULATOR")
    underlying_symbol: Mapped[str] = mapped_column(String(16), nullable=False)
    option_symbol: Mapped[str] = mapped_column(String(40), nullable=False)
    option_type: Mapped[str] = mapped_column(String(10), nullable=False)
    strike_price: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    expiration_date: Mapped[date] = mapped_column(Date, nullable=False)
    dte_at_entry: Mapped[int | None] = mapped_column(Integer, nullable=True)
    initial_quantity: Mapped[int] = mapped_column(Integer, default=0)
    current_open_quantity: Mapped[int] = mapped_column(Integer, default=0)
    entry_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    fully_closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_entry_cost: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    total_exit_value: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    fees: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    estimated_slippage: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    realized_pnl: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    return_percentage: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    initial_risk: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    r_multiple: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), default="OPEN")
    exit_reason: Mapped[str | None] = mapped_column(String(60), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="OPEN")
    orders: Mapped[list[Order]] = relationship(
        back_populates="trade_cycle", cascade="all, delete-orphan"
    )


class Order(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "orders"

    trade_cycle_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("trade_cycles.id"))
    broker: Mapped[str] = mapped_column(String(40), default="PAPER_SIMULATOR")
    broker_order_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    side: Mapped[str] = mapped_column(String(10), nullable=False)
    position_effect: Mapped[str] = mapped_column(String(20), nullable=False)
    order_type: Mapped[str] = mapped_column(String(20), default="LIMIT")
    requested_limit_price: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    filled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="PENDING")
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_broker_response_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    trade_cycle: Mapped[TradeCycle] = relationship(back_populates="orders")
    fills: Mapped[list[Fill]] = relationship(back_populates="order", cascade="all, delete-orphan")


class Fill(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "fills"

    order_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("orders.id"))
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    fill_price: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    bid_at_fill: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    ask_at_fill: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    midpoint_at_fill: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    quote_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    filled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fees: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    slippage: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    order: Mapped[Order] = relationship(back_populates="fills")


# --------------------------------------------------------------------------- #
# Snapshots, promotion, risk, audit
# --------------------------------------------------------------------------- #
class DailyAccountSnapshot(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "daily_account_snapshots"

    user_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("users.id"))
    mode: Mapped[str] = mapped_column(String(40), default="PAPER")
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    starting_equity: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    ending_equity: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    cash: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    realized_pnl: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    unrealized_pnl: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    daily_return: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    peak_equity: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    drawdown_percentage: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    open_position_count: Mapped[int] = mapped_column(Integer, default=0)

    __table_args__ = (UniqueConstraint("user_id", "mode", "snapshot_date"),)


class PromotionEvaluation(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "promotion_evaluations"

    user_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("users.id"))
    strategy_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    source_mode: Mapped[str] = mapped_column(String(40), nullable=False)
    target_mode: Mapped[str] = mapped_column(String(40), nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_trade_count: Mapped[int] = mapped_column(Integer, default=0)
    testing_duration_days: Mapped[int] = mapped_column(Integer, default=0)
    net_pnl: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    win_rate: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    loss_rate: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    breakeven_rate: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    profit_factor: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    dollar_expectancy: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    expectancy_r: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    maximum_drawdown: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    profitable_month_count: Mapped[int] = mapped_column(Integer, default=0)
    recent_profitable_month_count: Mapped[int] = mapped_column(Integer, default=0)
    safety_incident_count: Mapped[int] = mapped_column(Integer, default=0)
    operational_error_count: Mapped[int] = mapped_column(Integer, default=0)
    statistical_confidence_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_rules_json: Mapped[list] = mapped_column(JSONType, default=list)
    warnings_json: Mapped[list] = mapped_column(JSONType, default=list)


class RiskEvent(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "risk_events"

    user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, ForeignKey("users.id"), nullable=True)
    trade_cycle_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    severity: Mapped[str] = mapped_column(String(20), default="INFO")
    rule_name: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    action_taken: Mapped[str | None] = mapped_column(String(120), nullable=True)
    context_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditLog(UUIDMixin, Base):
    """Append-only audit log (spec §6.18). UPDATE/DELETE are blocked at the DB
    role level (see migration) and never performed by application code. A hash
    chain links each entry to the previous one for tamper-evidence."""

    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    severity: Mapped[str] = mapped_column(String(20), default="INFO")
    detail_json: Mapped[dict] = mapped_column(JSONType, default=dict)
    previous_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class KillSwitchState(UUIDMixin, TimestampMixin, Base):
    """Singleton row holding the global kill-switch state (spec §2.6)."""

    __tablename__ = "kill_switch_state"

    active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    blocks_paper: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    activated_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
