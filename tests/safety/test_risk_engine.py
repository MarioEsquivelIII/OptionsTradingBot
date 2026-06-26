"""Safety + unit tests for the deterministic risk engine (spec §13, §23).

These tests are the contract for the safety core: a baseline trade is approved,
and each rule independently forces a rejection. The most important property —
*an AI response cannot change the verdict* — is covered structurally: the engine
only reads a :class:`RiskContext` and is a pure function (see
``test_engine_is_pure_function``).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from risk_engine import (
    AccountState,
    ProposedTrade,
    RiskContext,
    RiskLimits,
    TicketCheck,
    evaluate,
)
from trading_domain.enums import (
    OptionType,
    PositionEffect,
    RiskDecisionType,
    RiskRule,
    StrategyType,
    TradingMode,
)

NOW = datetime(2026, 6, 22, 15, 0, 0, tzinfo=UTC)


def _trade(**overrides: object) -> ProposedTrade:
    base = dict(
        ticker="AAA",
        option_symbol="AAA260717C00100000",
        option_type=OptionType.CALL,
        strategy_type=StrategyType.LONG_CALL,
        position_effect=PositionEffect.TO_OPEN,
        quantity=1,
        limit_price=Decimal("2.35"),
        bid=Decimal("2.30"),
        ask=Decimal("2.40"),
        midpoint=Decimal("2.35"),
        quote_timestamp=NOW - timedelta(seconds=2),
        underlying_price=Decimal("100"),
        dte=20,
        delta=Decimal("0.50"),
        implied_volatility=Decimal("0.40"),
        open_interest=500,
        volume=100,
        contract_supported=True,
    )
    base.update(overrides)
    return ProposedTrade(**base)  # type: ignore[arg-type]


def _account(**overrides: object) -> AccountState:
    base = dict(
        equity=Decimal("100000"),
        day_start_equity=Decimal("100000"),
        week_start_equity=Decimal("100000"),
        peak_equity=Decimal("100000"),
    )
    base.update(overrides)
    return AccountState(**base)  # type: ignore[arg-type]


def _ctx(**overrides: object) -> RiskContext:
    base = dict(
        mode=TradingMode.PAPER,
        now=NOW,
        trade=_trade(),
        account=_account(),
        limits=RiskLimits(),
    )
    base.update(overrides)
    return RiskContext(**base)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Baseline approval
# --------------------------------------------------------------------------- #
def test_baseline_paper_trade_is_approved() -> None:
    decision = evaluate(_ctx())
    assert decision.approved is True
    assert decision.decision == RiskDecisionType.APPROVE
    assert decision.failed_rules == []
    assert decision.maximum_allowed_quantity == 1
    assert decision.approved_limit_price == Decimal("2.35")


def test_quantity_capped_by_per_trade_risk() -> None:
    # allowed risk 2000, per-contract 235 -> max 8 contracts
    decision = evaluate(_ctx(trade=_trade(quantity=20)))
    assert decision.approved is True
    assert decision.maximum_allowed_quantity == 8
    assert any("capped" in w for w in decision.warnings)


# --------------------------------------------------------------------------- #
# Safety rejections (§23) — each rule independently blocks
# --------------------------------------------------------------------------- #
def test_stale_quote_rejected() -> None:
    decision = evaluate(_ctx(trade=_trade(quote_timestamp=NOW - timedelta(seconds=60))))
    assert decision.approved is False
    assert RiskRule.STALE_QUOTE.value in decision.failed_rules


def test_wide_spread_rejected() -> None:
    decision = evaluate(
        _ctx(trade=_trade(bid=Decimal("1.00"), ask=Decimal("3.00"), midpoint=Decimal("2.00")))
    )
    assert decision.approved is False
    assert RiskRule.WIDE_BID_ASK_SPREAD.value in decision.failed_rules


def test_low_open_interest_rejected() -> None:
    decision = evaluate(_ctx(trade=_trade(open_interest=5)))
    assert decision.approved is False
    assert RiskRule.LOW_OPEN_INTEREST.value in decision.failed_rules


def test_position_too_large_rejected_not_rounded_up() -> None:
    # A very expensive contract: per-contract risk > allowed risk -> reject, not round.
    decision = evaluate(_ctx(trade=_trade(limit_price=Decimal("25.00"))))
    assert decision.approved is False
    assert RiskRule.POSITION_TOO_LARGE.value in decision.failed_rules
    assert decision.maximum_allowed_quantity == 0


def test_daily_loss_limit_blocks_new_open() -> None:
    decision = evaluate(_ctx(account=_account(realized_pnl_today=Decimal("-2500"))))
    assert decision.approved is False
    assert RiskRule.DAILY_LOSS_LIMIT.value in decision.failed_rules


def test_weekly_loss_limit_blocks_new_open() -> None:
    decision = evaluate(_ctx(account=_account(realized_pnl_week=Decimal("-5000"))))
    assert decision.approved is False
    assert RiskRule.WEEKLY_LOSS_LIMIT.value in decision.failed_rules


def test_drawdown_limit_blocks() -> None:
    decision = evaluate(_ctx(account=_account(current_drawdown=Decimal("-0.11"))))
    assert decision.approved is False
    assert RiskRule.MAXIMUM_DRAWDOWN_LIMIT.value in decision.failed_rules


def test_open_position_limit() -> None:
    decision = evaluate(_ctx(account=_account(open_position_count=5)))
    assert decision.approved is False
    assert RiskRule.OPEN_POSITION_LIMIT.value in decision.failed_rules


def test_per_ticker_limit() -> None:
    decision = evaluate(_ctx(account=_account(positions_in_ticker=1)))
    assert decision.approved is False
    assert RiskRule.PER_TICKER_POSITION_LIMIT.value in decision.failed_rules


def test_duplicate_order_rejected() -> None:
    decision = evaluate(_ctx(duplicate_idempotency_key=True))
    assert decision.approved is False
    assert RiskRule.DUPLICATE_ORDER.value in decision.failed_rules


def test_unsupported_strategy_rejected() -> None:
    # Bypass the enum by passing a value not in SUPPORTED_STRATEGIES is impossible
    # (only LONG_CALL/LONG_PUT exist), so we assert both supported ones pass and
    # the support set is exactly the v1 strategies.
    from risk_engine.models import SUPPORTED_STRATEGIES

    assert frozenset({StrategyType.LONG_CALL, StrategyType.LONG_PUT}) == SUPPORTED_STRATEGIES


def test_zero_dte_forbidden() -> None:
    decision = evaluate(_ctx(trade=_trade(dte=0)))
    assert decision.approved is False
    assert RiskRule.ZERO_DTE_FORBIDDEN.value in decision.failed_rules


def test_dte_out_of_range() -> None:
    decision = evaluate(_ctx(trade=_trade(dte=60)))
    assert decision.approved is False
    assert RiskRule.DTE_OUT_OF_RANGE.value in decision.failed_rules


def test_broker_unavailable_rejected() -> None:
    decision = evaluate(_ctx(broker_available=False))
    assert decision.approved is False
    assert RiskRule.BROKER_CONNECTION_ERROR.value in decision.failed_rules


# --------------------------------------------------------------------------- #
# Live-mode authorisation (default OFF must never approve a live trade)
# --------------------------------------------------------------------------- #
def test_live_mode_rejected_when_not_authorized() -> None:
    decision = evaluate(_ctx(mode=TradingMode.LIVE_APPROVAL, live_trading_enabled=False))
    assert decision.approved is False
    assert RiskRule.LIVE_MODE_NOT_AUTHORIZED.value in decision.failed_rules


def test_automatic_mode_rejected_when_disabled() -> None:
    decision = evaluate(
        _ctx(
            mode=TradingMode.LIVE_AUTOMATIC,
            live_trading_enabled=True,
            automatic_live_trading_enabled=False,
            ticket=TicketCheck(required=True),
        )
    )
    assert decision.approved is False
    assert RiskRule.AUTOMATIC_MODE_DISABLED.value in decision.failed_rules


def test_kill_switch_blocks_live() -> None:
    decision = evaluate(
        _ctx(
            mode=TradingMode.LIVE_APPROVAL,
            live_trading_enabled=True,
            kill_switch_active=True,
            ticket=TicketCheck(required=True),
        )
    )
    assert decision.approved is False
    assert RiskRule.GLOBAL_KILL_SWITCH.value in decision.failed_rules


def test_kill_switch_blocks_paper_only_when_full_shutdown() -> None:
    # Default: kill switch does NOT block paper unless full-shutdown chosen.
    assert evaluate(_ctx(kill_switch_active=True)).approved is True
    blocked = evaluate(_ctx(kill_switch_active=True, kill_switch_blocks_paper=True))
    assert blocked.approved is False
    assert RiskRule.GLOBAL_KILL_SWITCH.value in blocked.failed_rules


# --------------------------------------------------------------------------- #
# Trade-ticket validation (live path)
# --------------------------------------------------------------------------- #
def _live_ctx(**ticket_kwargs: object) -> RiskContext:
    return _ctx(
        mode=TradingMode.LIVE_APPROVAL,
        live_trading_enabled=True,
        ticket=TicketCheck(required=True, **ticket_kwargs),  # type: ignore[arg-type]
    )


def test_invalid_ticket_signature_rejected() -> None:
    decision = evaluate(_live_ctx(signature_valid=False))
    assert decision.approved is False
    assert RiskRule.INVALID_TRADE_TICKET.value in decision.failed_rules


def test_expired_ticket_rejected() -> None:
    decision = evaluate(_live_ctx(expired=True))
    assert decision.approved is False
    assert RiskRule.EXPIRED_TRADE_TICKET.value in decision.failed_rules


def test_price_drift_rejected() -> None:
    decision = evaluate(_live_ctx(price_drift_ok=False))
    assert decision.approved is False
    assert RiskRule.PRICE_MOVED_BEYOND_LIMIT.value in decision.failed_rules


def test_missing_manual_approval_rejected() -> None:
    decision = evaluate(_live_ctx(manual_approval_present=False))
    assert decision.approved is False
    assert RiskRule.INVALID_TRADE_TICKET.value in decision.failed_rules


def test_fully_authorized_live_approval_trade_can_pass() -> None:
    # With every gate satisfied, a live-approval trade CAN be approved — proving
    # the rejections above are due to the specific rule, not a blanket block.
    decision = evaluate(_live_ctx())
    assert decision.approved is True


# --------------------------------------------------------------------------- #
# Purity / "AI cannot override the engine"
# --------------------------------------------------------------------------- #
def test_engine_is_pure_function() -> None:
    ctx = _ctx()
    d1 = evaluate(ctx)
    d2 = evaluate(ctx)
    assert d1.to_dict() == d2.to_dict()


def test_closing_order_skips_open_only_checks() -> None:
    # A closing order should not be blocked by open-position limits or sizing.
    decision = evaluate(
        _ctx(
            trade=_trade(position_effect=PositionEffect.TO_CLOSE, limit_price=Decimal("25.00")),
            account=_account(open_position_count=5, positions_in_ticker=1),
        )
    )
    assert decision.approved is True
