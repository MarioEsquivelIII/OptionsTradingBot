"""Input/output data structures for the deterministic risk engine.

These are plain frozen dataclasses with ``Decimal`` money fields and tz-aware
datetimes. The engine is a pure function of these inputs — no I/O, no globals,
no AI. Whatever assembles a context (the application layer) is responsible for
truthfully populating it; the engine simply applies the rules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from trading_domain.enums import (
    OptionType,
    PositionEffect,
    RiskDecisionType,
    RiskRule,
    Severity,
    StrategyType,
    TradingMode,
)

ZERO = Decimal("0")

# Strategies actually permitted in version one. The engine treats anything else
# as UNSUPPORTED_STRATEGY regardless of database configuration.
SUPPORTED_STRATEGIES: frozenset[StrategyType] = frozenset(
    {StrategyType.LONG_CALL, StrategyType.LONG_PUT}
)


@dataclass(frozen=True)
class RiskLimits:
    """Configurable risk limits. Defaults match the spec's paper limits (§13)."""

    max_risk_per_trade_pct: Decimal = Decimal("0.02")
    max_daily_loss_pct: Decimal = Decimal("0.02")
    max_weekly_loss_pct: Decimal = Decimal("0.04")
    max_drawdown_pct: Decimal = Decimal("0.10")
    max_open_positions: int = 5
    max_positions_per_ticker: int = 1
    max_trades_per_day: int = 10
    min_dte: int = 7
    max_dte: int = 45
    min_delta: Decimal = Decimal("0.35")
    max_delta: Decimal = Decimal("0.70")
    max_bid_ask_spread_pct: Decimal = Decimal("0.15")
    min_open_interest: int = 100
    min_volume: int = 10
    quote_staleness_seconds: int = 15
    allow_zero_dte: bool = False
    per_contract_fee: Decimal = ZERO
    max_correlated_positions: int = 3

    @staticmethod
    def initial_live_defaults() -> RiskLimits:
        """Tighter limits for the first live mode (§13)."""
        return RiskLimits(
            max_risk_per_trade_pct=Decimal("0.02"),
            max_daily_loss_pct=Decimal("0.02"),
            max_weekly_loss_pct=Decimal("0.04"),
            max_drawdown_pct=Decimal("0.075"),
            max_open_positions=3,
            max_positions_per_ticker=1,
            max_trades_per_day=3,
        )


@dataclass(frozen=True)
class ProposedTrade:
    """A structured trade proposal produced upstream by option selection.

    The engine never sees free-form AI text — only this validated structure.
    """

    ticker: str
    option_symbol: str
    option_type: OptionType
    strategy_type: StrategyType
    position_effect: PositionEffect
    quantity: int
    limit_price: Decimal  # per-share premium limit
    bid: Decimal
    ask: Decimal
    midpoint: Decimal
    quote_timestamp: datetime  # tz-aware UTC
    underlying_price: Decimal
    dte: int
    delta: Decimal | None = None
    implied_volatility: Decimal | None = None
    open_interest: int | None = None
    volume: int | None = None
    contract_supported: bool = True

    @property
    def per_contract_risk(self) -> Decimal:
        """Max loss for one long contract at the limit price (premium × 100)."""
        from trading_domain.money import CONTRACT_MULTIPLIER

        return self.limit_price * CONTRACT_MULTIPLIER

    @property
    def relative_spread(self) -> Decimal | None:
        if self.midpoint <= ZERO:
            return None
        return (self.ask - self.bid) / self.midpoint


@dataclass(frozen=True)
class AccountState:
    """Snapshot of the account the trade would execute against."""

    equity: Decimal
    day_start_equity: Decimal
    week_start_equity: Decimal
    peak_equity: Decimal
    realized_pnl_today: Decimal = ZERO
    realized_pnl_week: Decimal = ZERO
    open_position_count: int = 0
    positions_in_ticker: int = 0
    correlated_open_positions: int = 0
    trades_today: int = 0
    current_drawdown: Decimal = ZERO  # ≤ 0

    @property
    def daily_loss(self) -> Decimal:
        """Positive magnitude of today's realized loss (0 if up)."""
        return (-self.realized_pnl_today) if self.realized_pnl_today < ZERO else ZERO

    @property
    def weekly_loss(self) -> Decimal:
        return (-self.realized_pnl_week) if self.realized_pnl_week < ZERO else ZERO


@dataclass(frozen=True)
class TicketCheck:
    """Pre-computed cryptographic/temporal ticket validation results.

    Signature verification and tamper detection happen in the ticket module
    (which owns the keys); the engine consumes the boolean verdicts so that
    "can this execute" has a single authority.
    """

    required: bool = False
    signature_valid: bool = True
    expired: bool = False
    price_drift_ok: bool = True
    manual_approval_present: bool = True


@dataclass(frozen=True)
class RiskContext:
    """Everything the engine needs to make a deterministic decision."""

    mode: TradingMode
    now: datetime  # tz-aware UTC
    trade: ProposedTrade
    account: AccountState
    limits: RiskLimits = field(default_factory=RiskLimits)
    ticket: TicketCheck = field(default_factory=TicketCheck)
    # Authorisation / environment flags (the application layer supplies these):
    live_trading_enabled: bool = False
    automatic_live_trading_enabled: bool = False
    kill_switch_active: bool = False
    kill_switch_blocks_paper: bool = False
    strategy_approved: bool = True
    model_approved: bool = True
    ticker_approved: bool = True
    broker_available: bool = True
    data_provider_available: bool = True
    duplicate_idempotency_key: bool = False


@dataclass(frozen=True)
class RuleResult:
    rule: RiskRule
    passed: bool
    severity: Severity
    detail: str

    @property
    def blocks(self) -> bool:
        """A failing rule blocks unless it is merely informational/low severity."""
        return not self.passed and self.severity in (
            Severity.MEDIUM,
            Severity.HIGH,
            Severity.CRITICAL,
        )


@dataclass
class RiskDecision:
    """Structured engine output (spec §13)."""

    approved: bool
    decision: RiskDecisionType
    rules_checked: list[str] = field(default_factory=list)
    failed_rules: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    maximum_allowed_quantity: int = 0
    approved_limit_price: Decimal | None = None
    results: list[RuleResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "approved": self.approved,
            "decision": self.decision.value,
            "rules_checked": self.rules_checked,
            "failed_rules": self.failed_rules,
            "warnings": self.warnings,
            "maximum_allowed_quantity": self.maximum_allowed_quantity,
            "approved_limit_price": (
                str(self.approved_limit_price) if self.approved_limit_price is not None else None
            ),
        }
