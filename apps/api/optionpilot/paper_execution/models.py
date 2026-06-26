"""Paper-execution value objects."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from trading_domain.enums import OrderSide, OrderStatus, PositionEffect


class BrokerFill(BaseModel):
    model_config = ConfigDict(frozen=True)

    quantity: int
    fill_price: Decimal
    bid_at_fill: Decimal
    ask_at_fill: Decimal
    midpoint_at_fill: Decimal
    quote_timestamp: datetime
    filled_at: datetime
    fees: Decimal
    slippage: Decimal


class BrokerOrder(BaseModel):
    model_config = ConfigDict(frozen=True)

    broker_order_id: str
    option_symbol: str
    side: OrderSide
    position_effect: PositionEffect
    quantity: int
    limit_price: Decimal
    status: OrderStatus
    submitted_at: datetime
    filled_quantity: int = 0
    average_fill_price: Decimal | None = None
    fills: list[BrokerFill] = []
    rejection_reason: str | None = None


class BrokerPosition(BaseModel):
    model_config = ConfigDict(frozen=True)

    option_symbol: str
    quantity: int
    average_price: Decimal  # per-share premium


class AccountSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    cash: Decimal
    equity: Decimal
    starting_equity: Decimal
    positions_market_value: Decimal
    open_position_count: int


class SubmitOrderRequest(BaseModel):
    """A validated request to the paper broker. The execution service builds this
    only after the deterministic risk engine has approved."""

    model_config = ConfigDict(frozen=True)

    idempotency_key: str
    option_symbol: str
    side: OrderSide
    position_effect: PositionEffect
    quantity: int
    limit_price: Decimal
    trade_cycle_id: UUID | None = None
