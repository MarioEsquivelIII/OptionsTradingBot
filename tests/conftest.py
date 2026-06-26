"""Top-level test configuration.

Forces hermetic providers BEFORE any Settings are read, so the test suite never
depends on the developer's local ``.env`` — no real LLM/market-data network calls,
no API-key usage, fully reproducible. Environment variables take precedence over
``.env`` in pydantic-settings, so these win regardless of what ``.env`` contains.
"""

from __future__ import annotations

import os

# Set at import time (pytest loads conftest before collecting tests), so the very
# first Settings() instantiation already sees these.
os.environ["OPTIONPILOT_ENV"] = "test"
os.environ["LLM_PROVIDER"] = "deterministic"  # never call OpenAI/Claude in tests
os.environ["MARKET_DATA_PROVIDER"] = "simulator"  # never hit Alpaca in tests
os.environ["PAPER_BROKER_PROVIDER"] = "simulator"
os.environ["NEWS_PROVIDER"] = "none"  # never hit Alpaca/Yahoo news in tests
os.environ["NEWS_INCLUDE_SEC"] = "false"
os.environ["SCAN_ENABLED"] = "false"  # no autonomous scanning during tests
os.environ["AUTO_TRADE_ENABLED"] = "false"  # no autonomous paper trades during tests
os.environ["LEARNING_ENABLED"] = "false"  # no outcome recording/eval during tests
os.environ["DEMO_MODE"] = "false"
# Ensure no stray real keys leak into provider construction during tests.
os.environ["OPENAI_API_KEY"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["ALPACA_API_KEY"] = ""
os.environ["ALPACA_API_SECRET"] = ""
