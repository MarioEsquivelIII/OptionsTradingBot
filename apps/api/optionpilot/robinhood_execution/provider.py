"""Live execution provider interface + value objects (spec §19).

IMPORTANT (verified 2026-06-22): Robinhood Agentic Trading currently supports
**equities only**. Options are NOT yet available, and the official MCP
(``https://agent.robinhood.com/mcp/trading``) is designed to be driven by an MCP
*client* (Claude/ChatGPT/Cursor) against a dedicated agentic account — not called
directly by an arbitrary backend with user funds.

Therefore this build ships a MOCK provider only. The real options adapter cannot
be implemented until Robinhood ships options support; when it does, the intended
flow is the signed trade-ticket handoff (OptionPilot issues an expiring ticket →
an authorised MCP agent submits it → broker status is written back). No live
order is ever placed by this code.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

from ..market_data.models import OptionContract, OptionQuote


class ConnectionStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    connected: bool
    broker: str
    environment: str
    account_reference: str | None = None
    supports_options: bool = False
    message: str = ""


class LiveAccountSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    account_reference: str
    cash: Decimal
    buying_power: Decimal
    equity: Decimal
    is_mock: bool = True


class BrokerOrderPreview(BaseModel):
    model_config = ConfigDict(frozen=True)

    accepted: bool
    estimated_price: Decimal | None
    estimated_cost: Decimal | None
    warnings: list[str] = []
    is_mock: bool = True


class BrokerOrderResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    submitted: bool
    broker_order_id: str | None
    status: str
    message: str = ""
    is_mock: bool = True


class BrokerOrderStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    broker_order_id: str
    status: str
    filled_quantity: int = 0
    average_fill_price: Decimal | None = None
    is_mock: bool = True


@runtime_checkable
class LiveExecutionProvider(Protocol):
    name: str

    async def verify_connection(self) -> ConnectionStatus: ...

    async def get_account_summary(self) -> LiveAccountSummary: ...

    async def get_option_chain(self, symbol: str) -> list[OptionContract]: ...

    async def get_option_quote(self, option_symbol: str) -> OptionQuote: ...

    async def review_order(self, ticket: object) -> BrokerOrderPreview: ...

    async def submit_order(self, ticket: object) -> BrokerOrderResult: ...

    async def get_order_status(self, broker_order_id: str) -> BrokerOrderStatus: ...

    async def cancel_order(self, broker_order_id: str) -> BrokerOrderResult: ...
