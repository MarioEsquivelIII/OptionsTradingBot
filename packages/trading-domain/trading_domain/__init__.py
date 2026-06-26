"""``trading_domain`` — pure, dependency-free domain vocabulary and financial
calculations for OptionPilot.

This package contains NO I/O (no database, network, or framework imports). That
invariant is enforced in CI by import-linter (see ``pyproject.toml``) so the
safety-critical financial logic stays deterministic and trivially testable.
"""

from __future__ import annotations

from . import enums, metrics, money
from .enums import (
    OptionType,
    OrderSide,
    OrderStatus,
    OrderType,
    PositionEffect,
    RecommendedAction,
    RiskRule,
    Severity,
    SignalDirection,
    StrategyType,
    TradeOutcome,
    TradingMode,
)
from .metrics import (
    PerformanceSummary,
    TradeRecord,
    classify_outcome,
    drawdown,
    initial_capital_at_risk,
    net_realized_pnl,
    profit_factor,
    r_multiple,
    summarize,
)
from .money import CONTRACT_MULTIPLIER, contract_cost, quantize_money, to_decimal

__all__ = [
    "CONTRACT_MULTIPLIER",
    "OptionType",
    "OrderSide",
    "OrderStatus",
    "OrderType",
    "PerformanceSummary",
    "PositionEffect",
    "RecommendedAction",
    "RiskRule",
    "Severity",
    "SignalDirection",
    "StrategyType",
    "TradeOutcome",
    "TradeRecord",
    "TradingMode",
    "classify_outcome",
    "contract_cost",
    "drawdown",
    "enums",
    "initial_capital_at_risk",
    "metrics",
    "money",
    "net_realized_pnl",
    "profit_factor",
    "quantize_money",
    "r_multiple",
    "summarize",
    "to_decimal",
]
