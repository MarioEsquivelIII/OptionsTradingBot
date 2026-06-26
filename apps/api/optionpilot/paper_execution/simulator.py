"""Deterministic in-process paper broker.

Maintains an internal ledger (cash, positions, orders, fills) so it can answer
the full :class:`PaperBroker` interface without any external service. Fills use
the pessimistic policy in :mod:`optionpilot.paper_execution.fills`. Quotes come
from an injected :class:`MarketDataProvider`, so a stored quote always backs
every fill (never an impossible fill).

Idempotency: a repeated ``idempotency_key`` returns the original order instead of
creating a duplicate — a second layer of duplicate protection beneath the risk
engine.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from trading_domain.enums import OrderSide, OrderStatus, PositionEffect
from trading_domain.money import CONTRACT_MULTIPLIER, quantize_money

from ..market_data.occ import parse_occ_symbol
from ..market_data.provider import MarketDataProvider
from .fills import simulate_fill
from .models import (
    AccountSummary,
    BrokerFill,
    BrokerOrder,
    BrokerPosition,
    SubmitOrderRequest,
)

Clock = Callable[[], datetime]
ZERO = Decimal("0")


class StaleQuoteError(Exception):
    """Raised when the broker refuses to act on a quote older than allowed."""


class SimulatedPaperBroker:
    name = "simulator"

    def __init__(
        self,
        market_data: MarketDataProvider,
        starting_equity: Decimal,
        *,
        clock: Clock | None = None,
        aggressiveness: Decimal = Decimal("0.75"),
        extra_slippage_bps: int = 0,
        per_contract_fee: Decimal = Decimal("0.00"),
        quote_staleness_seconds: int = 15,
        market_open: bool = True,
    ) -> None:
        self._md = market_data
        self._clock = clock or (lambda: datetime.now(UTC))
        self._aggr = aggressiveness
        self._slip_bps = extra_slippage_bps
        self._fee = per_contract_fee
        self._staleness = quote_staleness_seconds
        self.market_open = market_open

        self._starting_equity = quantize_money(starting_equity)
        self._cash = quantize_money(starting_equity)
        self._positions: dict[str, BrokerPosition] = {}
        self._orders: dict[str, BrokerOrder] = {}
        self._by_idem: dict[str, str] = {}

    # ----- helpers -----
    def _fees_for(self, quantity: int) -> Decimal:
        return quantize_money(self._fee * Decimal(quantity))

    async def _current_quote(
        self, option_symbol: str
    ) -> tuple[Decimal, Decimal, Decimal, datetime]:
        q = await self._md.get_option_quote(option_symbol)
        return q.bid, q.ask, q.midpoint, q.timestamp

    # ----- orders -----
    async def submit_limit_order(self, request: SubmitOrderRequest) -> BrokerOrder:
        # Idempotency: return the prior order for a repeated key.
        if request.idempotency_key in self._by_idem:
            return self._orders[self._by_idem[request.idempotency_key]]

        now = self._clock()
        order_id = f"sim-{uuid4().hex[:12]}"

        if not self.market_open:
            return self._record_rejected(request, order_id, now, "market is closed")

        bid, ask, midpoint, quote_ts = await self._current_quote(request.option_symbol)
        age = (now - quote_ts).total_seconds()
        if age < 0 or age > self._staleness:
            return self._record_rejected(request, order_id, now, f"stale quote ({age:.1f}s)")

        # A closing order can never exceed the held quantity.
        if request.position_effect == PositionEffect.TO_CLOSE:
            held = self._positions.get(request.option_symbol)
            held_qty = held.quantity if held else 0
            if held_qty < request.quantity:
                return self._record_rejected(
                    request, order_id, now, f"insufficient position ({held_qty} held)"
                )

        outcome = simulate_fill(
            side=request.side,
            quantity=request.quantity,
            limit_price=request.limit_price,
            bid=bid,
            ask=ask,
            aggressiveness=self._aggr,
            extra_slippage_bps=self._slip_bps,
        )

        if not outcome.filled or outcome.fill_price is None:
            # Valid but resting/unfilled (limit not reachable): ACCEPTED, no fills.
            order = BrokerOrder(
                broker_order_id=order_id,
                option_symbol=request.option_symbol,
                side=request.side,
                position_effect=request.position_effect,
                quantity=request.quantity,
                limit_price=request.limit_price,
                status=OrderStatus.ACCEPTED,
                submitted_at=now,
                rejection_reason=None,
            )
            self._store(order, request.idempotency_key)
            return order

        fees = self._fees_for(outcome.fill_quantity)
        fill = BrokerFill(
            quantity=outcome.fill_quantity,
            fill_price=outcome.fill_price,
            bid_at_fill=bid,
            ask_at_fill=ask,
            midpoint_at_fill=midpoint,
            quote_timestamp=quote_ts,
            filled_at=now,
            fees=fees,
            slippage=outcome.slippage_per_share,
        )
        self._apply_fill(request, fill)

        status = (
            OrderStatus.FILLED
            if outcome.fill_quantity == request.quantity
            else OrderStatus.PARTIALLY_FILLED
        )
        order = BrokerOrder(
            broker_order_id=order_id,
            option_symbol=request.option_symbol,
            side=request.side,
            position_effect=request.position_effect,
            quantity=request.quantity,
            limit_price=request.limit_price,
            status=status,
            submitted_at=now,
            filled_quantity=outcome.fill_quantity,
            average_fill_price=outcome.fill_price,
            fills=[fill],
        )
        self._store(order, request.idempotency_key)
        return order

    def _record_rejected(
        self, request: SubmitOrderRequest, order_id: str, now: datetime, reason: str
    ) -> BrokerOrder:
        order = BrokerOrder(
            broker_order_id=order_id,
            option_symbol=request.option_symbol,
            side=request.side,
            position_effect=request.position_effect,
            quantity=request.quantity,
            limit_price=request.limit_price,
            status=OrderStatus.REJECTED,
            submitted_at=now,
            rejection_reason=reason,
        )
        self._store(order, request.idempotency_key)
        return order

    def _store(self, order: BrokerOrder, idem: str) -> None:
        self._orders[order.broker_order_id] = order
        self._by_idem[idem] = order.broker_order_id

    def _apply_fill(self, request: SubmitOrderRequest, fill: BrokerFill) -> None:
        notional = quantize_money(fill.fill_price * CONTRACT_MULTIPLIER * Decimal(fill.quantity))
        if request.side == OrderSide.BUY:
            self._cash = quantize_money(self._cash - notional - fill.fees)
            self._add_to_position(request.option_symbol, fill.quantity, fill.fill_price)
        else:
            self._cash = quantize_money(self._cash + notional - fill.fees)
            self._reduce_position(request.option_symbol, fill.quantity)

    def _add_to_position(self, option_symbol: str, qty: int, price: Decimal) -> None:
        existing = self._positions.get(option_symbol)
        if existing is None:
            self._positions[option_symbol] = BrokerPosition(
                option_symbol=option_symbol, quantity=qty, average_price=price
            )
            return
        total_qty = existing.quantity + qty
        weighted = (existing.average_price * existing.quantity + price * qty) / Decimal(total_qty)
        self._positions[option_symbol] = BrokerPosition(
            option_symbol=option_symbol, quantity=total_qty, average_price=quantize_money(weighted)
        )

    def _reduce_position(self, option_symbol: str, qty: int) -> None:
        existing = self._positions.get(option_symbol)
        if existing is None:
            return
        remaining = existing.quantity - qty
        if remaining <= 0:
            del self._positions[option_symbol]
        else:
            self._positions[option_symbol] = existing.model_copy(update={"quantity": remaining})

    async def cancel_order(self, broker_order_id: str) -> BrokerOrder:
        order = self._orders[broker_order_id]
        if order.status in (OrderStatus.ACCEPTED, OrderStatus.PENDING):
            order = order.model_copy(update={"status": OrderStatus.CANCELLED})
            self._orders[broker_order_id] = order
        return order

    async def get_order(self, broker_order_id: str) -> BrokerOrder:
        return self._orders[broker_order_id]

    async def get_fills(self, broker_order_id: str) -> list[BrokerFill]:
        return list(self._orders[broker_order_id].fills)

    async def get_positions(self) -> list[BrokerPosition]:
        return list(self._positions.values())

    async def reconcile(self) -> list[BrokerPosition]:
        return await self.get_positions()

    async def get_account_summary(self) -> AccountSummary:
        market_value = ZERO
        for pos in self._positions.values():
            q = await self._md.get_option_quote(pos.option_symbol)
            market_value += q.midpoint * CONTRACT_MULTIPLIER * Decimal(pos.quantity)
        market_value = quantize_money(market_value)
        return AccountSummary(
            cash=self._cash,
            equity=quantize_money(self._cash + market_value),
            starting_equity=self._starting_equity,
            positions_market_value=market_value,
            open_position_count=len(self._positions),
        )

    async def close_position(
        self, option_symbol: str, quantity: int, limit_price: Decimal
    ) -> BrokerOrder:
        return await self.submit_limit_order(
            SubmitOrderRequest(
                idempotency_key=f"close-{option_symbol}-{uuid4().hex[:8]}",
                option_symbol=option_symbol,
                side=OrderSide.SELL,
                position_effect=PositionEffect.TO_CLOSE,
                quantity=quantity,
                limit_price=limit_price,
            )
        )

    async def simulate_expiration(self, as_of: date) -> list[BrokerOrder]:
        """Expire positions whose expiration <= as_of.

        Long options settle at intrinsic value vs. the simulated underlying:
        ITM positions credit intrinsic value, OTM expire worthless. A synthetic
        SELL order at the settlement price is recorded for the audit trail.
        """
        results: list[BrokerOrder] = []
        now = self._clock()
        for option_symbol, pos in list(self._positions.items()):
            parsed = parse_occ_symbol(option_symbol)
            if parsed.expiration > as_of:
                continue
            underlying = await self._md.get_underlying_quote(parsed.underlying)
            if parsed.option_type.value == "CALL":
                intrinsic = max(underlying.price - parsed.strike, ZERO)
            else:
                intrinsic = max(parsed.strike - underlying.price, ZERO)
            intrinsic = quantize_money(intrinsic)
            proceeds = quantize_money(intrinsic * CONTRACT_MULTIPLIER * Decimal(pos.quantity))
            self._cash = quantize_money(self._cash + proceeds)
            del self._positions[option_symbol]
            order_id = f"exp-{uuid4().hex[:10]}"
            order = BrokerOrder(
                broker_order_id=order_id,
                option_symbol=option_symbol,
                side=OrderSide.SELL,
                position_effect=PositionEffect.TO_CLOSE,
                quantity=pos.quantity,
                limit_price=intrinsic,
                status=OrderStatus.EXPIRED if intrinsic == ZERO else OrderStatus.FILLED,
                submitted_at=now,
                filled_quantity=pos.quantity,
                average_fill_price=intrinsic,
                fills=[
                    BrokerFill(
                        quantity=pos.quantity,
                        fill_price=intrinsic,
                        bid_at_fill=intrinsic,
                        ask_at_fill=intrinsic,
                        midpoint_at_fill=intrinsic,
                        quote_timestamp=now,
                        filled_at=now,
                        fees=ZERO,
                        slippage=ZERO,
                    )
                ],
            )
            self._orders[order_id] = order
            results.append(order)
        return results
