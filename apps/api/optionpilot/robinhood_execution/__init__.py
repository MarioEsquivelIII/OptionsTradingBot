"""Robinhood live-execution boundary.

The factory below is the single gate for obtaining a live provider. It raises
unless live execution is genuinely possible (master switch ON *and* a real,
non-mock provider configured). In this build that is impossible by construction
(Robinhood options agentic trading is unavailable), so only the mock is ever
returned. No live-execution code path runs during normal tests.
"""

from __future__ import annotations

from ..config import Settings
from ..market_data.provider import MarketDataProvider
from .mock import MockRobinhoodProvider
from .provider import (
    BrokerOrderPreview,
    BrokerOrderResult,
    BrokerOrderStatus,
    ConnectionStatus,
    LiveAccountSummary,
    LiveExecutionProvider,
)


class LiveExecutionDisabledError(RuntimeError):
    """Raised when live execution is requested but not permitted."""


def get_live_execution_provider(
    settings: Settings, market_data: MarketDataProvider
) -> LiveExecutionProvider:
    """Return a live-execution provider.

    Hard safety gate: a real (non-mock) provider is returned ONLY when
    ``settings.live_execution_possible`` is true. That property requires the
    master switch AND ``robinhood_provider == "live"`` — which is intentionally
    unwired in this build. Everything else gets the mock.
    """
    if settings.robinhood_provider == "live" and settings.live_execution_possible:
        # Intentionally unimplemented: Robinhood options agentic trading is not
        # available as of 2026-06. Wiring a real adapter here without verified
        # official support would violate safety rule §2.7.
        raise LiveExecutionDisabledError(
            "Real Robinhood options execution is not available (equities-only as of 2026-06). "
            "Use the signed trade-ticket handoff workflow when official support ships."
        )
    return MockRobinhoodProvider(market_data)


__all__ = [
    "BrokerOrderPreview",
    "BrokerOrderResult",
    "BrokerOrderStatus",
    "ConnectionStatus",
    "LiveAccountSummary",
    "LiveExecutionDisabledError",
    "LiveExecutionProvider",
    "MockRobinhoodProvider",
    "get_live_execution_provider",
]
