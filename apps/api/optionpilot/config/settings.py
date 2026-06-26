"""Central application settings.

SAFETY INVARIANT (spec §2.1): missing or invalid configuration always results in
live trading being **disabled**. Defaults here are the safe defaults; the booleans
``live_trading_enabled`` / ``automatic_live_trading_enabled`` are necessary but not
sufficient — the application also enforces an explicit, audited promotion flow.
"""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    # --- App ---
    optionpilot_env: str = "development"
    app_name: str = "OptionPilot"
    log_level: str = "INFO"
    log_json: bool = False

    # --- Live-trading master switches (DEFAULT: OFF) ---
    live_trading_enabled: bool = False
    automatic_live_trading_enabled: bool = False

    # --- Security ---
    secret_key: str = "dev-only-change-me"
    ticket_signing_key_pem: str = ""
    secrets_backend: str = "env"
    session_cookie_secure: bool = False
    access_token_ttl_minutes: int = 720

    # --- Default user (single-user local-first) ---
    default_user_email: str = "trader@optionpilot.local"
    default_user_password: str = "change-me-please"
    default_user_display_name: str = "Default Trader"
    default_user_timezone: str = "America/New_York"
    paper_starting_balance: Decimal = Decimal("100000.00")

    # --- Database / Redis ---
    database_url: str = "postgresql+asyncpg://optionpilot:optionpilot@localhost:5432/optionpilot"
    alembic_database_url: str = (
        "postgresql+psycopg://optionpilot:optionpilot@localhost:5432/optionpilot"
    )
    redis_url: str = "redis://localhost:6379/0"

    # --- CORS ---
    cors_allow_origins: str = "http://localhost:3000"

    # --- Providers ---
    market_data_provider: str = "simulator"
    paper_broker_provider: str = "simulator"
    alpaca_api_key: str = ""
    alpaca_api_secret: str = ""
    alpaca_paper_base_url: str = "https://paper-api.alpaca.markets"
    alpaca_data_base_url: str = "https://data.alpaca.markets"
    # Data feeds. Free "Basic" plan: stocks=iex, options=indicative.
    # Paid plans: stocks=sip, options=opra. The API defaults to the paid feeds,
    # so the free plan MUST request iex/indicative explicitly (else HTTP 403).
    alpaca_stock_feed: str = "iex"
    alpaca_option_feed: str = "indicative"
    robinhood_provider: str = "mock"
    robinhood_mcp_endpoint: str = "https://agent.robinhood.com/mcp/trading"

    # --- News intelligence (drives catalyst scoring; advisory, not execution) ---
    news_provider: str = "alpaca"  # alpaca | none  (Alpaca News + Google News + SEC)
    news_include_google: bool = True  # add Google News (broad multi-publisher aggregator)
    news_include_sec: bool = True  # add SEC EDGAR filings as a Tier-1 source
    news_lookback_days: int = 14
    news_max_articles: int = 30

    # --- Automatic opportunity scanner (news-driven discovery) ---
    scan_enabled: bool = True
    scan_universe: str = "AAPL,MSFT,NVDA,AMD,TSLA,AMZN,GOOGL,META,TTWO,NFLX"
    scan_interval_minutes: int = 60
    scan_dedup_hours: int = 6
    scan_max_tickers: int = 12

    # --- Autonomous paper trading (PAPER mode only; live stays disabled) ---
    # When on, the scanner doesn't just recommend — it opens the paper trade itself,
    # but ONLY for high-conviction, news-led setups that ALSO clear the deterministic
    # risk engine (never bypassed). A high catalyst/confidence bar and a per-day cap
    # keep it selective. This is paper-only and can never reach a live broker.
    # PAPER = PRACTICE: the bar is intentionally moderate so the bot trades regularly,
    # builds a real track record, and gets wins AND losses to learn from. It still only
    # acts on verified *news* catalysts that clear the deterministic risk engine — not
    # noise. Tighten these (catalyst 90, confidence 0.80, require_agreement) only when
    # promoting toward live. NOTE: the learning loop records EVERY opportunity's outcome
    # whether or not it traded, so this bar limits *practice*, not *learning*.
    auto_trade_enabled: bool = True
    auto_trade_min_catalyst: int = 70  # 0-100 conviction floor (practice bar)
    auto_trade_min_confidence: Decimal = Decimal("0.50")
    auto_trade_max_per_day: int = 10
    auto_trade_require_news_led: bool = True  # only act on verified news catalysts
    auto_trade_require_agreement: bool = False  # don't also require the price model to agree

    # --- Learning foundation (records how every opportunity played out) ---
    # Analytics only: builds the labelled dataset a model can later learn from. It
    # never changes live decisions on its own. Records each actionable opportunity
    # (traded or not) and re-prices the underlying on a schedule to label outcomes.
    learning_enabled: bool = True
    outcome_eval_interval_hours: int = 6
    outcome_eval_max: int = 200  # max OPEN outcomes re-priced per evaluation run

    # --- AI / LLM (advisory only; never touches execution, per §2.3) ---
    llm_provider: str = "deterministic"  # deterministic | claude | openai | qwen
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-4-8"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"
    openai_base_url: str = ""  # optional (Azure / OpenAI-compatible gateways)
    # Qwen (Alibaba) — OpenAI-compatible; cheaper/free. base_url blank => intl
    # DashScope endpoint (override for CN, or a local Ollama server).
    qwen_api_key: str = ""
    qwen_model: str = "qwen-plus"
    qwen_base_url: str = ""

    # --- Fill simulation ---
    sim_fill_aggressiveness: Decimal = Decimal("0.75")
    sim_extra_slippage_bps: int = 0
    quote_staleness_seconds: int = 15
    max_bid_ask_spread_pct: Decimal = Decimal("0.15")

    # --- Option selection (expiry chosen dynamically within these bounds) ---
    option_min_dte: int = 5
    option_max_dte: int = 120

    # --- Trade ticket ---
    ticket_ttl_seconds: int = 120
    ticket_max_price_drift_pct: Decimal = Decimal("0.02")

    # --- Outcome classification ---
    breakeven_tolerance_pct: Decimal = Decimal("0.001")

    # --- Demo ---
    demo_mode: bool = True

    # ----- Validators / derived safety properties -----
    @field_validator("sim_fill_aggressiveness")
    @classmethod
    def _clamp_aggr(cls, v: Decimal) -> Decimal:
        if v < 0 or v > 1:
            raise ValueError("SIM_FILL_AGGRESSIVENESS must be between 0 and 1")
        return v

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.optionpilot_env == "production"

    @property
    def live_execution_possible(self) -> bool:
        """Hard gate for ANY live code path.

        Returns True only when the master switch is on AND a real (non-mock)
        Robinhood provider is configured. In this build the real provider is
        intentionally unwired (options agentic trading is unavailable), so this
        is effectively always False — the safe default.
        """
        return self.live_trading_enabled and self.robinhood_provider == "live"

    @property
    def uses_alpaca(self) -> bool:
        return (
            self.market_data_provider == "alpaca" or self.paper_broker_provider == "alpaca"
        ) and bool(self.alpaca_api_key and self.alpaca_api_secret)


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor. Use this everywhere instead of instantiating."""
    return Settings()
