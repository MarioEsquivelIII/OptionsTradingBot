"""Safety tests for the live-execution boundary (spec §2.1, §2.7, §19, §23)."""

from __future__ import annotations

import pytest

from optionpilot.config import Settings
from optionpilot.market_data import SimulatedMarketDataProvider
from optionpilot.robinhood_execution import (
    LiveExecutionDisabledError,
    MockRobinhoodProvider,
    get_live_execution_provider,
)

pytestmark = pytest.mark.safety


def test_live_trading_disabled_by_default() -> None:
    s = Settings()
    assert s.live_trading_enabled is False
    assert s.automatic_live_trading_enabled is False
    assert s.live_execution_possible is False


def test_missing_config_cannot_enable_live() -> None:
    # Even if the master switch is flipped, a real provider is still required.
    s = Settings(live_trading_enabled=True)  # robinhood_provider stays "mock"
    assert s.live_execution_possible is False


def test_factory_returns_mock_by_default() -> None:
    s = Settings()
    provider = get_live_execution_provider(s, SimulatedMarketDataProvider())
    assert isinstance(provider, MockRobinhoodProvider)


async def test_mock_never_submits_real_order() -> None:
    provider = MockRobinhoodProvider(SimulatedMarketDataProvider())
    status = await provider.verify_connection()
    assert status.supports_options is False  # honest about 2026-06 reality
    result = await provider.submit_order(ticket=object())
    assert result.submitted is False
    assert result.is_mock is True


def test_factory_blocks_unverified_live_provider() -> None:
    # If someone forces live config, the factory refuses rather than placing a
    # real order against an unverified/unavailable options adapter.
    s = Settings(live_trading_enabled=True, robinhood_provider="live")
    assert s.live_execution_possible is True  # the property allows it...
    with pytest.raises(LiveExecutionDisabledError):  # ...but the factory hard-blocks
        get_live_execution_provider(s, SimulatedMarketDataProvider())
