"""The deterministic risk engine.

``evaluate(context)`` applies every rule in spec §13 and returns a structured
:class:`RiskDecision`. It is a *pure function*: identical inputs always produce
identical outputs. There is no path by which an AI/LLM response can change the
verdict — the engine only reads the validated :class:`RiskContext`.

Design notes
------------
* Every rule appends to ``rules_checked`` so the decision is fully auditable.
* A failing rule with severity ≥ MEDIUM blocks approval; LOW/INFO become warnings.
* Opening vs. closing: risk-increasing checks (sizing, open-position limits,
  loss-limit "no new risk") apply only to ``TO_OPEN`` orders.
"""

from __future__ import annotations

import math
from decimal import Decimal

from trading_domain.enums import (
    PositionEffect,
    RiskDecisionType,
    RiskRule,
    Severity,
    TradingMode,
)
from trading_domain.money import quantize_money

from .models import (
    SUPPORTED_STRATEGIES,
    ProposedTrade,
    RiskContext,
    RiskDecision,
    RuleResult,
)

ZERO = Decimal("0")


def _ok(rule: RiskRule, detail: str = "") -> RuleResult:
    return RuleResult(rule=rule, passed=True, severity=Severity.INFO, detail=detail)


def _fail(rule: RiskRule, severity: Severity, detail: str) -> RuleResult:
    return RuleResult(rule=rule, passed=False, severity=severity, detail=detail)


def _max_quantity_for_risk(trade: ProposedTrade, allowed_risk: Decimal) -> int:
    """Largest whole number of contracts whose total risk fits ``allowed_risk``.

    Risk is never rounded up to force a trade (spec §13): we floor.
    """
    per_contract = trade.per_contract_risk
    if per_contract <= ZERO:
        return 0
    return math.floor(allowed_risk / per_contract)


def evaluate(ctx: RiskContext) -> RiskDecision:
    """Evaluate all risk rules and return a structured decision."""
    results: list[RuleResult] = []
    trade = ctx.trade
    acct = ctx.account
    limits = ctx.limits
    is_open = trade.position_effect == PositionEffect.TO_OPEN

    # --- 1. Global kill switch (highest priority) ---------------------------
    kill_blocks = ctx.kill_switch_active and (ctx.mode.is_live or ctx.kill_switch_blocks_paper)
    if kill_blocks:
        results.append(
            _fail(RiskRule.GLOBAL_KILL_SWITCH, Severity.CRITICAL, "Global kill switch is active")
        )
    else:
        results.append(_ok(RiskRule.GLOBAL_KILL_SWITCH))

    # --- 2. Live / automatic authorisation ----------------------------------
    if ctx.mode.is_live:
        if not ctx.live_trading_enabled:
            results.append(
                _fail(
                    RiskRule.LIVE_MODE_NOT_AUTHORIZED,
                    Severity.CRITICAL,
                    "Live trading is not authorised (LIVE_TRADING_ENABLED is false)",
                )
            )
        else:
            results.append(_ok(RiskRule.LIVE_MODE_NOT_AUTHORIZED))
        if ctx.mode == TradingMode.LIVE_AUTOMATIC and not ctx.automatic_live_trading_enabled:
            results.append(
                _fail(
                    RiskRule.AUTOMATIC_MODE_DISABLED,
                    Severity.CRITICAL,
                    "Automatic live trading is disabled",
                )
            )
        else:
            results.append(_ok(RiskRule.AUTOMATIC_MODE_DISABLED))

    # --- 3. Strategy support & approval --------------------------------------
    if trade.strategy_type not in SUPPORTED_STRATEGIES:
        results.append(
            _fail(
                RiskRule.UNSUPPORTED_STRATEGY,
                Severity.CRITICAL,
                f"Strategy {trade.strategy_type} is not permitted in version one",
            )
        )
    else:
        results.append(_ok(RiskRule.UNSUPPORTED_STRATEGY))
    results.append(
        _ok(RiskRule.STRATEGY_NOT_APPROVED)
        if ctx.strategy_approved
        else _fail(RiskRule.STRATEGY_NOT_APPROVED, Severity.HIGH, "Strategy not approved for mode")
    )

    # --- 4. Model & ticker approval ------------------------------------------
    results.append(
        _ok(RiskRule.MODEL_NOT_APPROVED)
        if ctx.model_approved
        else _fail(RiskRule.MODEL_NOT_APPROVED, Severity.HIGH, "No approved (CHAMPION) model")
    )
    results.append(
        _ok(RiskRule.TICKER_NOT_APPROVED)
        if ctx.ticker_approved
        else _fail(RiskRule.TICKER_NOT_APPROVED, Severity.HIGH, "Ticker not approved")
    )

    # --- 5. Contract support --------------------------------------------------
    results.append(
        _ok(RiskRule.UNSUPPORTED_CONTRACT)
        if trade.contract_supported
        else _fail(RiskRule.UNSUPPORTED_CONTRACT, Severity.HIGH, "Contract unsupported by broker")
    )

    # --- 6. Quote freshness ---------------------------------------------------
    age = (ctx.now - trade.quote_timestamp).total_seconds()
    if age < 0 or age > limits.quote_staleness_seconds:
        results.append(
            _fail(
                RiskRule.STALE_QUOTE,
                Severity.HIGH,
                f"Quote age {age:.1f}s exceeds {limits.quote_staleness_seconds}s limit",
            )
        )
    else:
        results.append(_ok(RiskRule.STALE_QUOTE))

    # --- 7. Bid/ask spread ----------------------------------------------------
    rel = trade.relative_spread
    if rel is None or rel > limits.max_bid_ask_spread_pct:
        results.append(
            _fail(
                RiskRule.WIDE_BID_ASK_SPREAD,
                Severity.MEDIUM,
                f"Relative spread {rel} exceeds {limits.max_bid_ask_spread_pct}",
            )
        )
    else:
        results.append(_ok(RiskRule.WIDE_BID_ASK_SPREAD))

    # --- 8. Liquidity: open interest & volume --------------------------------
    if trade.open_interest is not None and trade.open_interest < limits.min_open_interest:
        results.append(
            _fail(
                RiskRule.LOW_OPEN_INTEREST,
                Severity.MEDIUM,
                f"OI {trade.open_interest} < {limits.min_open_interest}",
            )
        )
    else:
        results.append(_ok(RiskRule.LOW_OPEN_INTEREST))
    if trade.volume is not None and trade.volume < limits.min_volume:
        results.append(
            _fail(RiskRule.LOW_VOLUME, Severity.LOW, f"Volume {trade.volume} < {limits.min_volume}")
        )
    else:
        results.append(_ok(RiskRule.LOW_VOLUME))

    # --- 9. DTE limits (incl. 0DTE prohibition) ------------------------------
    if trade.dte == 0 and not limits.allow_zero_dte:
        results.append(
            _fail(RiskRule.ZERO_DTE_FORBIDDEN, Severity.CRITICAL, "0DTE options are not permitted")
        )
    elif is_open and not (limits.min_dte <= trade.dte <= limits.max_dte):
        results.append(
            _fail(
                RiskRule.DTE_OUT_OF_RANGE,
                Severity.MEDIUM,
                f"DTE {trade.dte} outside [{limits.min_dte}, {limits.max_dte}]",
            )
        )
    else:
        results.append(_ok(RiskRule.DTE_OUT_OF_RANGE))

    # --- 10. Delta range (opening only) --------------------------------------
    if is_open and trade.delta is not None:
        abs_delta = trade.delta.copy_abs()
        if not (limits.min_delta <= abs_delta <= limits.max_delta):
            results.append(
                _fail(
                    RiskRule.DELTA_OUT_OF_RANGE,
                    Severity.LOW,
                    f"|delta| {abs_delta} outside [{limits.min_delta}, {limits.max_delta}]",
                )
            )
        else:
            results.append(_ok(RiskRule.DELTA_OUT_OF_RANGE))

    # --- 11. Position sizing / per-trade risk (opening only) -----------------
    max_qty = 0
    if is_open:
        allowed_risk = quantize_money(acct.equity * limits.max_risk_per_trade_pct)
        max_qty = _max_quantity_for_risk(trade, allowed_risk)
        if max_qty < 1:
            results.append(
                _fail(
                    RiskRule.POSITION_TOO_LARGE,
                    Severity.HIGH,
                    f"One contract risk {trade.per_contract_risk} exceeds allowed {allowed_risk}",
                )
            )
        else:
            results.append(_ok(RiskRule.POSITION_TOO_LARGE))
    else:
        max_qty = trade.quantity  # closing: quantity bounded by open position elsewhere

    # --- 12. Loss limits (block new risk) ------------------------------------
    if is_open:
        daily_cap = acct.day_start_equity * limits.max_daily_loss_pct
        if acct.daily_loss >= daily_cap and daily_cap > ZERO:
            results.append(
                _fail(
                    RiskRule.DAILY_LOSS_LIMIT,
                    Severity.HIGH,
                    f"Daily loss {acct.daily_loss} reached cap {quantize_money(daily_cap)}",
                )
            )
        else:
            results.append(_ok(RiskRule.DAILY_LOSS_LIMIT))

        weekly_cap = acct.week_start_equity * limits.max_weekly_loss_pct
        if acct.weekly_loss >= weekly_cap and weekly_cap > ZERO:
            results.append(
                _fail(
                    RiskRule.WEEKLY_LOSS_LIMIT,
                    Severity.HIGH,
                    f"Weekly loss {acct.weekly_loss} reached cap {quantize_money(weekly_cap)}",
                )
            )
        else:
            results.append(_ok(RiskRule.WEEKLY_LOSS_LIMIT))

    # --- 13. Drawdown limit (applies always; would also trigger suspension) --
    if acct.current_drawdown <= -limits.max_drawdown_pct:
        results.append(
            _fail(
                RiskRule.MAXIMUM_DRAWDOWN_LIMIT,
                Severity.HIGH,
                f"Drawdown {acct.current_drawdown} breached -{limits.max_drawdown_pct}",
            )
        )
    else:
        results.append(_ok(RiskRule.MAXIMUM_DRAWDOWN_LIMIT))

    # --- 14. Open-position / per-ticker / per-day limits (opening only) ------
    if is_open:
        if acct.open_position_count >= limits.max_open_positions:
            results.append(
                _fail(
                    RiskRule.OPEN_POSITION_LIMIT,
                    Severity.MEDIUM,
                    f"{acct.open_position_count} open ≥ {limits.max_open_positions}",
                )
            )
        else:
            results.append(_ok(RiskRule.OPEN_POSITION_LIMIT))

        if acct.positions_in_ticker >= limits.max_positions_per_ticker:
            results.append(
                _fail(
                    RiskRule.PER_TICKER_POSITION_LIMIT,
                    Severity.MEDIUM,
                    f"{acct.positions_in_ticker} in {trade.ticker} ≥ "
                    f"{limits.max_positions_per_ticker}",
                )
            )
        else:
            results.append(_ok(RiskRule.PER_TICKER_POSITION_LIMIT))

        if acct.trades_today >= limits.max_trades_per_day:
            results.append(
                _fail(
                    RiskRule.MAX_TRADES_PER_DAY,
                    Severity.MEDIUM,
                    f"{acct.trades_today} trades today ≥ {limits.max_trades_per_day}",
                )
            )
        else:
            results.append(_ok(RiskRule.MAX_TRADES_PER_DAY))

        if acct.correlated_open_positions >= limits.max_correlated_positions:
            results.append(
                _fail(
                    RiskRule.CORRELATED_EXPOSURE,
                    Severity.LOW,
                    f"Correlated exposure {acct.correlated_open_positions} high",
                )
            )
        else:
            results.append(_ok(RiskRule.CORRELATED_EXPOSURE))

    # --- 15. Duplicate / idempotency -----------------------------------------
    results.append(
        _fail(RiskRule.DUPLICATE_ORDER, Severity.CRITICAL, "Duplicate idempotency key")
        if ctx.duplicate_idempotency_key
        else _ok(RiskRule.DUPLICATE_ORDER)
    )

    # --- 16. Availability -----------------------------------------------------
    results.append(
        _ok(RiskRule.BROKER_CONNECTION_ERROR)
        if ctx.broker_available
        else _fail(RiskRule.BROKER_CONNECTION_ERROR, Severity.HIGH, "Broker unavailable")
    )
    results.append(
        _ok(RiskRule.DATA_PROVIDER_UNAVAILABLE)
        if ctx.data_provider_available
        else _fail(RiskRule.DATA_PROVIDER_UNAVAILABLE, Severity.HIGH, "Data provider unavailable")
    )

    # --- 17. Trade-ticket validation (live / when required) ------------------
    if ctx.ticket.required:
        if not ctx.ticket.signature_valid:
            results.append(
                _fail(RiskRule.INVALID_TRADE_TICKET, Severity.CRITICAL, "Ticket signature invalid")
            )
        else:
            results.append(_ok(RiskRule.INVALID_TRADE_TICKET))
        if ctx.ticket.expired:
            results.append(
                _fail(RiskRule.EXPIRED_TRADE_TICKET, Severity.CRITICAL, "Ticket expired")
            )
        else:
            results.append(_ok(RiskRule.EXPIRED_TRADE_TICKET))
        if not ctx.ticket.price_drift_ok:
            results.append(
                _fail(
                    RiskRule.PRICE_MOVED_BEYOND_LIMIT,
                    Severity.HIGH,
                    "Quote drifted beyond ticket tolerance since approval",
                )
            )
        else:
            results.append(_ok(RiskRule.PRICE_MOVED_BEYOND_LIMIT))
        if ctx.mode == TradingMode.LIVE_APPROVAL and not ctx.ticket.manual_approval_present:
            results.append(
                _fail(
                    RiskRule.INVALID_TRADE_TICKET,
                    Severity.CRITICAL,
                    "Manual approval required but absent",
                )
            )

    # --- Aggregate ------------------------------------------------------------
    rules_checked = [r.rule.value for r in results]
    failed = [r.rule.value for r in results if r.blocks]
    warnings = [f"{r.rule.value}: {r.detail}" for r in results if not r.passed and not r.blocks]
    approved = len(failed) == 0

    # Final approved quantity: never exceeds requested or the risk-derived max.
    approved_qty = 0
    approved_price: Decimal | None = None
    if approved:
        approved_qty = min(trade.quantity, max_qty) if is_open else trade.quantity
        if is_open and approved_qty < trade.quantity:
            warnings.append(
                f"{RiskRule.POSITION_TOO_LARGE.value}: quantity capped to {approved_qty} by risk"
            )
        approved_price = trade.limit_price

    return RiskDecision(
        approved=approved,
        decision=RiskDecisionType.APPROVE if approved else RiskDecisionType.REJECT,
        rules_checked=rules_checked,
        failed_rules=failed,
        warnings=warnings,
        maximum_allowed_quantity=approved_qty,
        approved_limit_price=approved_price,
        results=results,
    )
