"""Provider-agnostic paper-broker interface (spec §8).

Concrete implementations: the in-house deterministic simulator (default) and an
optional Alpaca paper adapter. The execution service depends only on this
Protocol, never on a concrete broker.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Protocol, runtime_checkable

from .models import AccountSummary, BrokerFill, BrokerOrder, BrokerPosition, SubmitOrderRequest


@runtime_checkable
class PaperBroker(Protocol):
    name: str

    async def submit_limit_order(self, request: SubmitOrderRequest) -> BrokerOrder: ...

    async def cancel_order(self, broker_order_id: str) -> BrokerOrder: ...

    async def get_order(self, broker_order_id: str) -> BrokerOrder: ...

    async def get_fills(self, broker_order_id: str) -> list[BrokerFill]: ...

    async def get_positions(self) -> list[BrokerPosition]: ...

    async def get_account_summary(self) -> AccountSummary: ...

    async def close_position(
        self, option_symbol: str, quantity: int, limit_price: Decimal
    ) -> BrokerOrder: ...

    async def simulate_expiration(self, as_of: date) -> list[BrokerOrder]: ...

    async def reconcile(self) -> list[BrokerPosition]: ...
