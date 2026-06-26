"""Process-level provider wiring.

Selects the market-data provider and paper broker from settings (deterministic
simulator by default; Alpaca only when keys are present), and holds the singleton
ticket signer, nonce store and LLM provider.

The paper-broker simulator keeps an in-process ledger; in this build it is a
process singleton (reconstructing it from the DB on restart is a documented
follow-up). ``reset_providers()`` exists so tests get a clean broker per case.
"""

from __future__ import annotations

from ..ai import LLMProvider, get_llm_provider
from ..config import Settings, get_settings
from ..market_data.provider import MarketDataProvider
from ..market_data.simulator import SimulatedMarketDataProvider
from ..paper_execution.simulator import SimulatedPaperBroker
from ..ticket import InMemoryNonceStore, NonceStore, TicketSigner


class Providers:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.market_data: MarketDataProvider = self._build_market_data(settings)
        self.paper_broker = SimulatedPaperBroker(
            self.market_data,
            starting_equity=settings.paper_starting_balance,
            aggressiveness=settings.sim_fill_aggressiveness,
            extra_slippage_bps=settings.sim_extra_slippage_bps,
            quote_staleness_seconds=settings.quote_staleness_seconds,
        )
        self.ticket_signer = TicketSigner.from_pem(
            settings.ticket_signing_key_pem, default_ttl_seconds=settings.ticket_ttl_seconds
        )
        self.nonce_store: NonceStore = InMemoryNonceStore()
        self.llm: LLMProvider = get_llm_provider(settings)
        self.news_provider = self._build_news(settings)

    @staticmethod
    def _build_news(settings: Settings):
        """Assemble the news providers: Alpaca News (needs keys) + SEC EDGAR (Tier-1)."""
        from ..news_intelligence import (
            AlpacaNewsProvider,
            GoogleNewsRSSProvider,
            MultiSourceNewsProvider,
            SecEdgarNewsProvider,
        )

        enabled = settings.news_provider != "none"
        providers = []
        if enabled and settings.alpaca_api_key and settings.alpaca_api_secret:
            providers.append(AlpacaNewsProvider(settings))
        if enabled and settings.news_include_google:
            providers.append(GoogleNewsRSSProvider())
        if enabled and settings.news_include_sec:
            providers.append(SecEdgarNewsProvider(lookback_days=settings.news_lookback_days))
        return MultiSourceNewsProvider(providers)

    @staticmethod
    def _build_market_data(settings: Settings) -> MarketDataProvider:
        if settings.market_data_provider == "alpaca" and settings.uses_alpaca:
            # The Alpaca adapter is feature-flagged; without verified keys we fall
            # back to the deterministic simulator (never used in tests).
            try:
                from ..market_data.alpaca import AlpacaMarketDataProvider

                return AlpacaMarketDataProvider(settings)
            except Exception:  # pragma: no cover - optional dependency / network
                return SimulatedMarketDataProvider()
        return SimulatedMarketDataProvider()


_providers: Providers | None = None


def get_providers() -> Providers:
    global _providers
    if _providers is None:
        _providers = Providers(get_settings())
    return _providers


def reset_providers(settings: Settings | None = None) -> Providers:
    """Rebuild the provider container (used by tests for a clean broker)."""
    global _providers
    _providers = Providers(settings or get_settings())
    return _providers
