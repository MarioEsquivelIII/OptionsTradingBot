"""Canonical domain enumerations for OptionPilot.

This module is intentionally dependency-free (pure standard library). It is the
shared vocabulary used across the risk engine, persistence layer, services and
API. Keep string values stable: they are persisted to the database and exposed
over the API.
"""

from __future__ import annotations

from enum import Enum


class StrEnum(str, Enum):
    """A string enum whose ``value`` is also its ``str`` representation."""

    def __str__(self) -> str:  # pragma: no cover - trivial
        return str(self.value)


class TradingMode(StrEnum):
    """Operating modes. The application always starts in ``PAPER``."""

    PAPER = "PAPER"
    SHADOW = "SHADOW"
    LIVE_APPROVAL = "LIVE_APPROVAL"
    LIVE_AUTOMATIC = "LIVE_AUTOMATIC"
    SUSPENDED = "SUSPENDED"

    @property
    def is_live(self) -> bool:
        """Whether this mode can place real-money orders."""
        return self in (TradingMode.LIVE_APPROVAL, TradingMode.LIVE_AUTOMATIC)


class TradeOutcome(StrEnum):
    """Lifecycle/terminal classification of a trade cycle."""

    OPEN = "OPEN"
    WIN = "WIN"
    LOSS = "LOSS"
    BREAKEVEN = "BREAKEVEN"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    ASSIGNED = "ASSIGNED"
    EXERCISED = "EXERCISED"
    ERROR = "ERROR"


class TradeCycleStatus(StrEnum):
    """Operational status of a trade cycle (orthogonal to financial outcome)."""

    PENDING = "PENDING"
    OPENING = "OPENING"
    OPEN = "OPEN"
    CLOSING = "CLOSING"
    CLOSED = "CLOSED"
    CANCELLED = "CANCELLED"
    ERROR = "ERROR"


class RequestedDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    AI_DECIDES = "AI_DECIDES"


class SignalDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class StrategyType(StrEnum):
    """Version-one strategies only. Defined-risk spreads are reserved for later
    and intentionally NOT enabled here."""

    LONG_CALL = "LONG_CALL"
    LONG_PUT = "LONG_PUT"
    # Reserved (NOT enabled in v1): VERTICAL_DEBIT_SPREAD, etc.


class OptionType(StrEnum):
    CALL = "CALL"
    PUT = "PUT"


class RecommendedAction(StrEnum):
    BUY_CALL = "BUY_CALL"
    BUY_PUT = "BUY_PUT"
    WATCH = "WATCH"
    NO_TRADE = "NO_TRADE"
    REJECTED_BY_RISK_ENGINE = "REJECTED_BY_RISK_ENGINE"


class RecommendationStatus(StrEnum):
    PROPOSED = "PROPOSED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    PAPER_TRADED = "PAPER_TRADED"
    LIVE_TRADED = "LIVE_TRADED"
    EXPIRED = "EXPIRED"


class SignalSourceType(StrEnum):
    USER_IDEA = "USER_IDEA"
    AI_DISCOVERED = "AI_DISCOVERED"
    SCHEDULED_SCAN = "SCHEDULED_SCAN"
    MANUAL_TEST = "MANUAL_TEST"


class OrderSide(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class PositionEffect(StrEnum):
    TO_OPEN = "TO_OPEN"
    TO_CLOSE = "TO_CLOSE"


class OrderType(StrEnum):
    """Only LIMIT is permitted in v1. Unrestricted market orders are disallowed."""

    LIMIT = "LIMIT"


class OrderStatus(StrEnum):
    PENDING = "PENDING"
    SUBMITTED = "SUBMITTED"
    ACCEPTED = "ACCEPTED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"

    @property
    def is_terminal(self) -> bool:
        return self in (
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
            OrderStatus.EXPIRED,
        )


class BrokerName(StrEnum):
    PAPER_SIMULATOR = "PAPER_SIMULATOR"
    ALPACA_PAPER = "ALPACA_PAPER"
    ROBINHOOD_AGENTIC = "ROBINHOOD_AGENTIC"  # mock only in this build


class BrokerEnvironment(StrEnum):
    PAPER = "PAPER"
    LIVE = "LIVE"


class ModelStatus(StrEnum):
    TRAINING = "TRAINING"
    CHALLENGER = "CHALLENGER"
    CHAMPION = "CHAMPION"
    REJECTED = "REJECTED"
    RETIRED = "RETIRED"


class EventType(StrEnum):
    GOVERNMENT_CONTRACT = "GOVERNMENT_CONTRACT"
    PARTNERSHIP = "PARTNERSHIP"
    MERGER_ACQUISITION = "MERGER_ACQUISITION"
    EARNINGS = "EARNINGS"
    GUIDANCE_CHANGE = "GUIDANCE_CHANGE"
    FDA_DECISION = "FDA_DECISION"
    REGULATORY_ACTION = "REGULATORY_ACTION"
    LAWSUIT = "LAWSUIT"
    CYBERSECURITY_INCIDENT = "CYBERSECURITY_INCIDENT"
    PRODUCT_LAUNCH = "PRODUCT_LAUNCH"
    PRODUCT_CANCELLATION = "PRODUCT_CANCELLATION"
    EXECUTIVE_CHANGE = "EXECUTIVE_CHANGE"
    SUPPLY_AGREEMENT = "SUPPLY_AGREEMENT"
    CUSTOMER_WIN = "CUSTOMER_WIN"
    CUSTOMER_LOSS = "CUSTOMER_LOSS"
    BANKRUPTCY_RISK = "BANKRUPTCY_RISK"
    CAPITAL_RAISE = "CAPITAL_RAISE"
    INSIDER_TRANSACTION = "INSIDER_TRANSACTION"
    SEC_FILING = "SEC_FILING"
    ANALYST_ACTION = "ANALYST_ACTION"
    OTHER = "OTHER"


class RelationshipType(StrEnum):
    DIRECT_CONTRACTOR = "DIRECT_CONTRACTOR"
    SUPPLIER = "SUPPLIER"
    CUSTOMER = "CUSTOMER"
    PARTNER = "PARTNER"
    COMPETITOR = "COMPETITOR"
    ACQUISITION_TARGET = "ACQUISITION_TARGET"
    ACQUIRER = "ACQUIRER"
    INDUSTRY_ASSOCIATION = "INDUSTRY_ASSOCIATION"
    REGULATED_ENTITY = "REGULATED_ENTITY"
    OTHER = "OTHER"


class SourceTier(StrEnum):
    """Credibility tiers. Tier 4 can create a lead but never justifies a trade."""

    TIER_1 = "TIER_1"  # primary evidence (filings, official announcements)
    TIER_2 = "TIER_2"  # high-quality independent reporting
    TIER_3 = "TIER_3"  # secondary analysis
    TIER_4 = "TIER_4"  # unverified (social media, anonymous)


class SourceType(StrEnum):
    SEC_FILING = "SEC_FILING"
    COMPANY_IR = "COMPANY_IR"
    GOV_CONTRACT_DB = "GOV_CONTRACT_DB"
    GOV_ANNOUNCEMENT = "GOV_ANNOUNCEMENT"
    COURT_FILING = "COURT_FILING"
    REGULATORY = "REGULATORY"
    EARNINGS_REPORT = "EARNINGS_REPORT"
    NEWS_WIRE = "NEWS_WIRE"
    FINANCIAL_NEWS = "FINANCIAL_NEWS"
    TRADE_PUBLICATION = "TRADE_PUBLICATION"
    ANALYST_RESEARCH = "ANALYST_RESEARCH"
    SOCIAL_MEDIA = "SOCIAL_MEDIA"
    USER_PROVIDED = "USER_PROVIDED"
    OTHER = "OTHER"


class VerificationStatus(StrEnum):
    UNVERIFIED = "UNVERIFIED"
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    CONTRADICTED = "CONTRADICTED"
    REJECTED = "REJECTED"


class RiskRule(StrEnum):
    """Named risk rules. Each maps to a deterministic check in the risk engine."""

    STALE_QUOTE = "STALE_QUOTE"
    POSITION_TOO_LARGE = "POSITION_TOO_LARGE"
    DAILY_LOSS_LIMIT = "DAILY_LOSS_LIMIT"
    WEEKLY_LOSS_LIMIT = "WEEKLY_LOSS_LIMIT"
    MAXIMUM_DRAWDOWN_LIMIT = "MAXIMUM_DRAWDOWN_LIMIT"
    DUPLICATE_ORDER = "DUPLICATE_ORDER"
    WIDE_BID_ASK_SPREAD = "WIDE_BID_ASK_SPREAD"
    LOW_OPEN_INTEREST = "LOW_OPEN_INTEREST"
    LOW_VOLUME = "LOW_VOLUME"
    MODEL_NOT_APPROVED = "MODEL_NOT_APPROVED"
    STRATEGY_NOT_APPROVED = "STRATEGY_NOT_APPROVED"
    LIVE_MODE_NOT_AUTHORIZED = "LIVE_MODE_NOT_AUTHORIZED"
    AUTOMATIC_MODE_DISABLED = "AUTOMATIC_MODE_DISABLED"
    EXPIRED_TRADE_TICKET = "EXPIRED_TRADE_TICKET"
    INVALID_TRADE_TICKET = "INVALID_TRADE_TICKET"
    PRICE_MOVED_BEYOND_LIMIT = "PRICE_MOVED_BEYOND_LIMIT"
    UNSUPPORTED_CONTRACT = "UNSUPPORTED_CONTRACT"
    BROKER_CONNECTION_ERROR = "BROKER_CONNECTION_ERROR"
    GLOBAL_KILL_SWITCH = "GLOBAL_KILL_SWITCH"
    # Additional deterministic checks used by the engine:
    TICKER_NOT_APPROVED = "TICKER_NOT_APPROVED"
    DTE_OUT_OF_RANGE = "DTE_OUT_OF_RANGE"
    DELTA_OUT_OF_RANGE = "DELTA_OUT_OF_RANGE"
    OPEN_POSITION_LIMIT = "OPEN_POSITION_LIMIT"
    PER_TICKER_POSITION_LIMIT = "PER_TICKER_POSITION_LIMIT"
    MAX_TRADES_PER_DAY = "MAX_TRADES_PER_DAY"
    EXISTING_POSITION = "EXISTING_POSITION"
    CORRELATED_EXPOSURE = "CORRELATED_EXPOSURE"
    DATA_PROVIDER_UNAVAILABLE = "DATA_PROVIDER_UNAVAILABLE"
    UNSUPPORTED_STRATEGY = "UNSUPPORTED_STRATEGY"
    ZERO_DTE_FORBIDDEN = "ZERO_DTE_FORBIDDEN"


class Severity(StrEnum):
    INFO = "INFO"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class RiskDecisionType(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class AuditEventType(StrEnum):
    AUTH = "AUTH"
    SETTINGS_CHANGE = "SETTINGS_CHANGE"
    RISK_LIMIT_CHANGE = "RISK_LIMIT_CHANGE"
    MODE_PROMOTION_REQUEST = "MODE_PROMOTION_REQUEST"
    MODE_PROMOTION_APPROVAL = "MODE_PROMOTION_APPROVAL"
    BROKER_CONNECTION = "BROKER_CONNECTION"
    TRADE_RECOMMENDATION = "TRADE_RECOMMENDATION"
    RISK_DECISION = "RISK_DECISION"
    ORDER_SUBMISSION = "ORDER_SUBMISSION"
    ORDER_RESPONSE = "ORDER_RESPONSE"
    KILL_SWITCH = "KILL_SWITCH"
    MODEL_PROMOTION = "MODEL_PROMOTION"
    MANUAL_OVERRIDE = "MANUAL_OVERRIDE"


class AnalysisStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    ANALYZING = "ANALYZING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class PromotionResult(StrEnum):
    PASSED = "PASSED"
    FAILED = "FAILED"
