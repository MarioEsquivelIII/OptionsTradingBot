"""Restricted execution service.

The ONLY component that turns an approved recommendation into orders. It always
runs the deterministic risk engine first; an AI response can never reach the
broker without passing it. For paper mode it uses the paper broker; live mode is
gated off entirely in this build.

Flow (open): quote → ProposedTrade → risk engine → (approved) paper broker →
persist Order/Fills + TradeCycle. (close): symmetric, updating the cycle and, on
full close, classifying WIN/LOSS/BREAKEVEN and computing R-multiple.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from risk_engine import ProposedTrade, RiskContext, RiskLimits, TicketCheck, evaluate
from risk_engine.models import RiskDecision
from trading_domain.enums import (
    AuditEventType,
    OptionType,
    OrderSide,
    OrderStatus,
    PositionEffect,
    RecommendationStatus,
    Severity,
    StrategyType,
    TradeCycleStatus,
    TradeOutcome,
    TradingMode,
)
from trading_domain.metrics import classify_outcome, initial_capital_at_risk, r_multiple
from trading_domain.money import quantize_money

from ..core import kill_switch
from ..core.audit import write_audit_log
from ..core.providers import Providers
from ..db.models import Fill, Order, RiskEvent, TradeCycle, TradeRecommendation, TradeSignal, User
from ..market_data.occ import parse_occ_symbol
from ..paper_execution.models import BrokerOrder, SubmitOrderRequest
from .account import build_account_state


@dataclass
class ExecutionResult:
    approved: bool
    decision: RiskDecision
    trade_cycle: TradeCycle | None = None
    order: Order | None = None
    message: str = ""


def _risk_limits(profile_defaults: RiskLimits, settings_staleness: int) -> RiskLimits:
    return profile_defaults


async def _persist_order_and_fills(
    session: AsyncSession,
    trade_cycle: TradeCycle,
    broker_order: BrokerOrder,
    idempotency_key: str,
) -> Order:
    order = Order(
        trade_cycle_id=trade_cycle.id,
        broker=trade_cycle.broker,
        broker_order_reference=broker_order.broker_order_id,
        idempotency_key=idempotency_key,
        side=broker_order.side.value,
        position_effect=broker_order.position_effect.value,
        order_type="LIMIT",
        requested_limit_price=broker_order.limit_price,
        quantity=broker_order.quantity,
        submitted_at=broker_order.submitted_at,
        status=broker_order.status.value,
        rejection_reason=broker_order.rejection_reason,
        raw_broker_response_json={"broker_order_id": broker_order.broker_order_id},
    )
    if broker_order.status in (OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED):
        order.filled_at = broker_order.fills[-1].filled_at if broker_order.fills else None
    session.add(order)
    await session.flush()
    for f in broker_order.fills:
        session.add(
            Fill(
                order_id=order.id,
                quantity=f.quantity,
                fill_price=f.fill_price,
                bid_at_fill=f.bid_at_fill,
                ask_at_fill=f.ask_at_fill,
                midpoint_at_fill=f.midpoint_at_fill,
                quote_timestamp=f.quote_timestamp,
                filled_at=f.filled_at,
                fees=f.fees,
                slippage=f.slippage,
            )
        )
    await session.flush()
    return order


class ExecutionService:
    def __init__(self, session: AsyncSession, providers: Providers) -> None:
        self.session = session
        self.providers = providers
        self.settings = providers.settings

    async def _base_context(
        self, user: User, trade: ProposedTrade, *, ticket_required: bool, now: datetime
    ) -> RiskContext:
        ks_active = await kill_switch.is_active(self.session)
        account = await build_account_state(
            self.session, user, self.providers, ticker=trade.ticker, now=now
        )
        mode = TradingMode(user.current_mode)
        limits = RiskLimits(
            quote_staleness_seconds=self.settings.quote_staleness_seconds,
            max_bid_ask_spread_pct=self.settings.max_bid_ask_spread_pct,
            min_dte=self.settings.option_min_dte,
            max_dte=self.settings.option_max_dte,
        )
        return RiskContext(
            mode=mode,
            now=now,
            trade=trade,
            account=account,
            limits=limits,
            ticket=TicketCheck(required=ticket_required),
            live_trading_enabled=self.settings.live_trading_enabled,
            automatic_live_trading_enabled=self.settings.automatic_live_trading_enabled,
            kill_switch_active=ks_active,
            kill_switch_blocks_paper=(
                await kill_switch.get_or_create_state(self.session)
            ).blocks_paper,
            strategy_approved=True,
            model_approved=True,
            ticker_approved=True,
            broker_available=True,
            data_provider_available=True,
        )

    async def _record_risk_failures(self, user: User, decision: RiskDecision, ticker: str) -> None:
        for rule in decision.failed_rules:
            self.session.add(
                RiskEvent(
                    user_id=user.id,
                    severity=Severity.HIGH.value,
                    rule_name=rule,
                    description=f"Risk engine rejected trade on {ticker}: {rule}",
                    action_taken="Order blocked",
                    context_json={"warnings": decision.warnings},
                )
            )
        await write_audit_log(
            self.session,
            event_type=AuditEventType.RISK_DECISION,
            action="REJECT" if not decision.approved else "APPROVE",
            user_id=user.id,
            entity_type="ticker",
            entity_id=ticker,
            severity=Severity.MEDIUM if not decision.approved else Severity.INFO,
            detail=decision.to_dict(),
        )

    async def open_from_recommendation(
        self, user: User, recommendation: TradeRecommendation, *, now: datetime | None = None
    ) -> ExecutionResult:
        now = now or datetime.now(UTC)
        if not recommendation.contract_symbol:
            return ExecutionResult(
                False, _empty_reject("recommendation has no contract"), message="no contract"
            )

        parsed = parse_occ_symbol(recommendation.contract_symbol)
        quote = await self.providers.market_data.get_option_quote(recommendation.contract_symbol)
        quantity = recommendation.suggested_quantity or 1
        limit_price = recommendation.maximum_entry_price or quote.ask
        strategy_type = (
            StrategyType.LONG_CALL
            if parsed.option_type == OptionType.CALL
            else StrategyType.LONG_PUT
        )
        trade = ProposedTrade(
            ticker=parsed.underlying,
            option_symbol=recommendation.contract_symbol,
            option_type=parsed.option_type,
            strategy_type=strategy_type,
            position_effect=PositionEffect.TO_OPEN,
            quantity=quantity,
            limit_price=limit_price,
            bid=quote.bid,
            ask=quote.ask,
            midpoint=quote.midpoint,
            quote_timestamp=quote.timestamp,
            underlying_price=quote.underlying_price or parsed.strike,
            dte=(parsed.expiration - now.date()).days,
            delta=quote.delta,
            implied_volatility=quote.implied_volatility,
            open_interest=quote.open_interest,
            volume=quote.volume,
            contract_supported=True,
        )
        ctx = await self._base_context(user, trade, ticket_required=False, now=now)
        decision = evaluate(ctx)
        await self._record_risk_failures(user, decision, parsed.underlying)

        if not decision.approved:
            recommendation.status = RecommendationStatus.REJECTED.value
            recommendation.rejection_reasons_json = {
                "failed_rules": decision.failed_rules,
                "warnings": decision.warnings,
            }
            await self.session.flush()
            return ExecutionResult(False, decision, message="rejected by risk engine")

        # Link the model version responsible for this trade (traceability, §6.12).
        signal = await self.session.get(TradeSignal, recommendation.signal_id)
        model_version_id = signal.model_version_id if signal else None

        approved_qty = decision.maximum_allowed_quantity
        idem = f"open-{recommendation.id}"
        broker_order = await self.providers.paper_broker.submit_limit_order(
            SubmitOrderRequest(
                idempotency_key=idem,
                option_symbol=recommendation.contract_symbol,
                side=OrderSide.BUY,
                position_effect=PositionEffect.TO_OPEN,
                quantity=approved_qty,
                limit_price=limit_price,
            )
        )
        filled_qty = broker_order.filled_quantity
        entry_cost = quantize_money(
            sum((f.fill_price * 100 * f.quantity for f in broker_order.fills), Decimal("0"))
        )
        fees = quantize_money(sum((f.fees for f in broker_order.fills), Decimal("0")))
        slippage = quantize_money(
            sum((f.slippage * 100 * f.quantity for f in broker_order.fills), Decimal("0"))
        )
        initial_risk = initial_capital_at_risk(entry_cost, fees)

        cycle = TradeCycle(
            user_id=user.id,
            recommendation_id=recommendation.id,
            strategy_id=None,
            model_version_id=model_version_id,
            mode=user.current_mode,
            broker=self.providers.paper_broker.name.upper(),
            underlying_symbol=parsed.underlying,
            option_symbol=recommendation.contract_symbol,
            option_type=parsed.option_type.value,
            strike_price=parsed.strike,
            expiration_date=parsed.expiration,
            dte_at_entry=trade.dte,
            initial_quantity=filled_qty,
            current_open_quantity=filled_qty,
            entry_started_at=now,
            total_entry_cost=entry_cost,
            fees=fees,
            estimated_slippage=slippage,
            initial_risk=initial_risk,
            outcome=TradeOutcome.OPEN.value,
            status=(
                TradeCycleStatus.OPEN.value if filled_qty > 0 else TradeCycleStatus.PENDING.value
            ),
        )
        self.session.add(cycle)
        await self.session.flush()
        order = await _persist_order_and_fills(self.session, cycle, broker_order, idem)

        recommendation.status = RecommendationStatus.PAPER_TRADED.value
        await write_audit_log(
            self.session,
            event_type=AuditEventType.ORDER_SUBMISSION,
            action="OPEN",
            user_id=user.id,
            entity_type="trade_cycle",
            entity_id=str(cycle.id),
            detail={
                "option_symbol": cycle.option_symbol,
                "quantity": filled_qty,
                "status": broker_order.status.value,
            },
        )
        await self.session.flush()
        msg = "opened" if filled_qty > 0 else "order accepted but not filled (limit unreachable)"
        return ExecutionResult(True, decision, trade_cycle=cycle, order=order, message=msg)

    async def close_trade(
        self,
        user: User,
        cycle: TradeCycle,
        quantity: int,
        *,
        reason: str = "USER_MANUAL",
        now: datetime | None = None,
    ) -> ExecutionResult:
        now = now or datetime.now(UTC)
        qty = min(quantity, cycle.current_open_quantity)
        if qty <= 0:
            return ExecutionResult(
                False, _empty_reject("nothing to close"), message="no open quantity"
            )

        quote = await self.providers.market_data.get_option_quote(cycle.option_symbol)
        opt_type = OptionType(cycle.option_type)
        trade = ProposedTrade(
            ticker=cycle.underlying_symbol,
            option_symbol=cycle.option_symbol,
            option_type=opt_type,
            strategy_type=StrategyType.LONG_CALL
            if opt_type == OptionType.CALL
            else StrategyType.LONG_PUT,
            position_effect=PositionEffect.TO_CLOSE,
            quantity=qty,
            limit_price=quote.bid,  # marketable limit to exit
            bid=quote.bid,
            ask=quote.ask,
            midpoint=quote.midpoint,
            quote_timestamp=quote.timestamp,
            underlying_price=quote.underlying_price or cycle.strike_price,
            dte=(cycle.expiration_date - now.date()).days,
            delta=quote.delta,
            open_interest=quote.open_interest,
            volume=quote.volume,
        )
        ctx = await self._base_context(user, trade, ticket_required=False, now=now)
        decision = evaluate(ctx)
        await self._record_risk_failures(user, decision, cycle.underlying_symbol)
        if not decision.approved:
            return ExecutionResult(
                False, decision, trade_cycle=cycle, message="close blocked by risk engine"
            )

        idem = f"close-{cycle.id}-{cycle.current_open_quantity}-{qty}"
        broker_order = await self.providers.paper_broker.submit_limit_order(
            SubmitOrderRequest(
                idempotency_key=idem,
                option_symbol=cycle.option_symbol,
                side=OrderSide.SELL,
                position_effect=PositionEffect.TO_CLOSE,
                quantity=qty,
                limit_price=quote.bid,
            )
        )
        exit_value = quantize_money(
            sum((f.fill_price * 100 * f.quantity for f in broker_order.fills), Decimal("0"))
        )
        fees = quantize_money(sum((f.fees for f in broker_order.fills), Decimal("0")))
        closed_qty = broker_order.filled_quantity

        cycle.total_exit_value = quantize_money(cycle.total_exit_value + exit_value)
        cycle.fees = quantize_money(cycle.fees + fees)
        cycle.current_open_quantity -= closed_qty
        order = await _persist_order_and_fills(self.session, cycle, broker_order, idem)

        if cycle.current_open_quantity <= 0:
            realized = quantize_money(cycle.total_exit_value - cycle.total_entry_cost - cycle.fees)
            cycle.realized_pnl = realized
            cycle.r_multiple = r_multiple(realized, cycle.initial_risk)
            cycle.return_percentage = (
                (realized / cycle.initial_risk) if cycle.initial_risk > 0 else None
            )
            cycle.outcome = classify_outcome(
                realized, cycle.initial_risk, self.settings.breakeven_tolerance_pct
            ).value
            cycle.status = TradeCycleStatus.CLOSED.value
            cycle.fully_closed_at = now
            cycle.exit_reason = reason
        else:
            cycle.status = TradeCycleStatus.OPEN.value

        await write_audit_log(
            self.session,
            event_type=AuditEventType.ORDER_SUBMISSION,
            action="CLOSE",
            user_id=user.id,
            entity_type="trade_cycle",
            entity_id=str(cycle.id),
            detail={
                "closed_quantity": closed_qty,
                "remaining": cycle.current_open_quantity,
                "outcome": cycle.outcome,
            },
        )
        await self.session.flush()
        return ExecutionResult(True, decision, trade_cycle=cycle, order=order, message="closed")


def _empty_reject(msg: str) -> RiskDecision:
    from trading_domain.enums import RiskDecisionType

    return RiskDecision(approved=False, decision=RiskDecisionType.REJECT, warnings=[msg])
