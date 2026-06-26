"""Mock Robinhood agentic provider.

A safe stand-in that NEVER places a real order. ``submit_order`` always reports a
simulated/blocked result and is clearly flagged ``is_mock=True``. Reflects the
real-world constraint that options agentic trading is unavailable as of 2026-06.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from ..market_data.models import OptionContract, OptionQuote
from ..market_data.provider import MarketDataProvider
from .provider import (
    BrokerOrderPreview,
    BrokerOrderResult,
    BrokerOrderStatus,
    ConnectionStatus,
    LiveAccountSummary,
)


class MockRobinhoodProvider:
    """Feature-flagged mock. Never used during tests; never executes real orders."""

    name = "robinhood-mock"

    def __init__(
        self, market_data: MarketDataProvider, account_reference: str = "mock-agentic-001"
    ) -> None:
        self._md = market_data
        self._account_reference = account_reference

    async def verify_connection(self) -> ConnectionStatus:
        return ConnectionStatus(
            connected=True,
            broker="ROBINHOOD_AGENTIC",
            environment="MOCK",
            account_reference=self._account_reference,
            supports_options=False,  # honest: options not available yet
            message=(
                "MOCK adapter. Robinhood Agentic Trading supports equities only as of "
                "2026-06; options are not yet available. No real orders are placed."
            ),
        )

    async def get_account_summary(self) -> LiveAccountSummary:
        return LiveAccountSummary(
            account_reference=self._account_reference,
            cash=Decimal("0"),
            buying_power=Decimal("0"),
            equity=Decimal("0"),
            is_mock=True,
        )

    async def get_option_chain(self, symbol: str) -> list[OptionContract]:
        # Surface simulated chain data only; clearly a mock, not Robinhood data.
        from datetime import timedelta

        today = date.today()
        return await self._md.get_option_chain(symbol, today, today + timedelta(days=45))

    async def get_option_quote(self, option_symbol: str) -> OptionQuote:
        return await self._md.get_option_quote(option_symbol)

    async def review_order(self, ticket: object) -> BrokerOrderPreview:
        return BrokerOrderPreview(
            accepted=False,
            estimated_price=None,
            estimated_cost=None,
            warnings=[
                "MOCK: live options execution is unavailable; order not previewable for real"
            ],
            is_mock=True,
        )

    async def submit_order(self, ticket: object) -> BrokerOrderResult:
        return BrokerOrderResult(
            submitted=False,
            broker_order_id=None,
            status="BLOCKED_MOCK",
            message="MOCK provider never submits real orders. Live execution is disabled.",
            is_mock=True,
        )

    async def get_order_status(self, broker_order_id: str) -> BrokerOrderStatus:
        return BrokerOrderStatus(
            broker_order_id=broker_order_id, status="BLOCKED_MOCK", is_mock=True
        )

    async def cancel_order(self, broker_order_id: str) -> BrokerOrderResult:
        return BrokerOrderResult(
            submitted=False, broker_order_id=broker_order_id, status="BLOCKED_MOCK", is_mock=True
        )
