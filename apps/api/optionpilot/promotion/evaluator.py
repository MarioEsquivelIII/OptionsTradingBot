"""Promotion-gate evaluator (spec §15).

Produces a structured, per-rule readiness report. A strategy is promotable only
when **every critical rule passes**; non-critical shortfalls become warnings. A
single failed critical rule keeps the next mode LOCKED (spec §16.7).

This module is pure: it takes a :class:`PromotionInputs` snapshot (assembled from
the database by the application) and returns a :class:`PromotionEvaluation`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from trading_domain.enums import TradingMode

from .statistics import ConfidenceInterval, bootstrap_mean_ci


@dataclass(frozen=True)
class PromotionGateConfig:
    """Configurable thresholds for the paper→shadow gate (defaults per §15.1)."""

    min_completed_trades: int = 200
    min_testing_days: int = 182  # ~6 months
    min_trades_per_strategy: int = 30
    min_profit_factor: Decimal = Decimal("1.35")
    min_r_expectancy: Decimal = Decimal("0.10")
    max_drawdown: Decimal = Decimal("0.10")
    min_profitable_recent_months: int = 4
    recent_month_window: int = 5
    max_single_trade_profit_share: Decimal = Decimal("0.30")
    max_single_ticker_profit_share: Decimal = Decimal("0.40")
    min_market_regimes: int = 2
    min_clean_operational_days: int = 60


@dataclass(frozen=True)
class PromotionInputs:
    source_mode: TradingMode
    target_mode: TradingMode
    completed_trade_count: int
    testing_duration_days: int
    trades_per_strategy: dict[str, int]
    net_pnl: Decimal
    profit_factor: Decimal | None
    r_expectancy: Decimal
    max_drawdown: Decimal  # negative
    recent_month_profitable: list[bool]  # most recent months
    single_trade_profit_share: Decimal | None
    single_ticker_profit_share: Decimal | None
    market_regime_count: int
    expiration_failures: int
    duplicate_order_incidents: int
    unauthorized_strategy_incidents: int
    stale_quote_executions: int
    risk_limit_bypasses: int
    days_without_critical_incident: int
    r_multiples: list[float]


@dataclass(frozen=True)
class PromotionRuleResult:
    name: str
    label: str
    passed: bool
    critical: bool
    detail: str


@dataclass
class PromotionEvaluation:
    source_mode: TradingMode
    target_mode: TradingMode
    passed: bool
    rules: list[PromotionRuleResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failed_rules: list[str] = field(default_factory=list)
    statistical_confidence: dict[str, object] = field(default_factory=dict)

    @property
    def status_label(self) -> str:
        return "ELIGIBLE" if self.passed else "LOCKED"


def _rule(
    rules: list[PromotionRuleResult],
    *,
    name: str,
    label: str,
    passed: bool,
    detail: str,
    critical: bool = True,
) -> None:
    rules.append(
        PromotionRuleResult(name=name, label=label, passed=passed, critical=critical, detail=detail)
    )


def evaluate_paper_to_shadow(
    inp: PromotionInputs, config: PromotionGateConfig | None = None
) -> PromotionEvaluation:
    cfg = config or PromotionGateConfig()
    rules: list[PromotionRuleResult] = []

    _rule(
        rules,
        name="completed_trades",
        label=f"At least {cfg.min_completed_trades} completed paper trades",
        passed=inp.completed_trade_count >= cfg.min_completed_trades,
        detail=f"{inp.completed_trade_count}/{cfg.min_completed_trades}",
    )
    _rule(
        rules,
        name="testing_duration",
        label=f"At least {cfg.min_testing_days} days of forward paper trading",
        passed=inp.testing_duration_days >= cfg.min_testing_days,
        detail=f"{inp.testing_duration_days}/{cfg.min_testing_days} days",
    )
    strat_ok = all(
        c >= cfg.min_trades_per_strategy for c in inp.trades_per_strategy.values()
    ) and bool(inp.trades_per_strategy)
    _rule(
        rules,
        name="trades_per_strategy",
        label=f"At least {cfg.min_trades_per_strategy} trades per enabled strategy",
        passed=strat_ok,
        detail=", ".join(f"{k}:{v}" for k, v in inp.trades_per_strategy.items()) or "none",
    )
    _rule(
        rules,
        name="positive_net_pnl",
        label="Positive net P&L after slippage and fees",
        passed=inp.net_pnl > 0,
        detail=str(inp.net_pnl),
    )
    pf_ok = inp.profit_factor is not None and inp.profit_factor >= cfg.min_profit_factor
    _rule(
        rules,
        name="profit_factor",
        label=f"Profit factor >= {cfg.min_profit_factor}",
        passed=pf_ok,
        detail=str(inp.profit_factor),
    )
    _rule(
        rules,
        name="r_expectancy",
        label=f"Average expectancy >= +{cfg.min_r_expectancy}R per trade",
        passed=inp.r_expectancy >= cfg.min_r_expectancy,
        detail=f"{inp.r_expectancy}R",
    )
    _rule(
        rules,
        name="max_drawdown",
        label=f"Maximum drawdown <= {cfg.max_drawdown}",
        passed=inp.max_drawdown >= -cfg.max_drawdown,
        detail=str(inp.max_drawdown),
    )
    profitable_recent = sum(
        1 for ok in inp.recent_month_profitable[: cfg.recent_month_window] if ok
    )
    _rule(
        rules,
        name="recent_months",
        label=f"Positive in >= {cfg.min_profitable_recent_months} of recent "
        f"{cfg.recent_month_window} months",
        passed=profitable_recent >= cfg.min_profitable_recent_months,
        detail=f"{profitable_recent}/{cfg.recent_month_window}",
    )
    trade_conc_ok = (
        inp.single_trade_profit_share is None
        or inp.single_trade_profit_share <= cfg.max_single_trade_profit_share
    )
    _rule(
        rules,
        name="trade_concentration",
        label="No single trade dominates total profit",
        passed=trade_conc_ok,
        detail=str(inp.single_trade_profit_share),
    )
    ticker_conc_ok = (
        inp.single_ticker_profit_share is None
        or inp.single_ticker_profit_share <= cfg.max_single_ticker_profit_share
    )
    _rule(
        rules,
        name="ticker_concentration",
        label="No single ticker dominates total profit",
        passed=ticker_conc_ok,
        detail=str(inp.single_ticker_profit_share),
    )
    _rule(
        rules,
        name="market_regimes",
        label=f"Results across >= {cfg.min_market_regimes} market regimes",
        passed=inp.market_regime_count >= cfg.min_market_regimes,
        detail=f"{inp.market_regime_count} regimes",
        critical=False,
    )

    # Operational safety incidents (all critical, all must be zero).
    for name, label, count in [
        (
            "expiration_failures",
            "No unresolved expiration-management failures",
            inp.expiration_failures,
        ),
        ("duplicate_orders", "No duplicate-order incidents", inp.duplicate_order_incidents),
        (
            "unauthorized_strategy",
            "No unauthorized-strategy incidents",
            inp.unauthorized_strategy_incidents,
        ),
        ("stale_quote_exec", "No stale-quote executions", inp.stale_quote_executions),
        ("risk_bypasses", "No risk-limit bypasses", inp.risk_limit_bypasses),
    ]:
        _rule(rules, name=name, label=label, passed=count == 0, detail=f"{count} incidents")

    _rule(
        rules,
        name="clean_operational_window",
        label=f"At least {cfg.min_clean_operational_days} days without a critical incident",
        passed=inp.days_without_critical_incident >= cfg.min_clean_operational_days,
        detail=f"{inp.days_without_critical_incident} days",
    )

    # Statistical reliability (§15.2): lower bound of 95% bootstrap CI for R > 0.
    ci: ConfidenceInterval = (
        bootstrap_mean_ci(inp.r_multiples)
        if inp.r_multiples
        else ConfidenceInterval(0.0, 0.0, 0.0, 0.95)
    )
    _rule(
        rules,
        name="bootstrap_r_lower_bound",
        label="Lower bound of 95% bootstrap CI for R expectancy > 0",
        passed=ci.low > 0,
        detail=f"95% CI [{ci.low:.3f}, {ci.high:.3f}]",
    )

    failed = [r.name for r in rules if r.critical and not r.passed]
    warnings = [f"{r.label}: {r.detail}" for r in rules if not r.critical and not r.passed]
    passed = len(failed) == 0

    return PromotionEvaluation(
        source_mode=inp.source_mode,
        target_mode=inp.target_mode,
        passed=passed,
        rules=rules,
        warnings=warnings,
        failed_rules=failed,
        statistical_confidence={
            "r_expectancy_ci_low": ci.low,
            "r_expectancy_ci_point": ci.point,
            "r_expectancy_ci_high": ci.high,
            "confidence": ci.confidence,
        },
    )
