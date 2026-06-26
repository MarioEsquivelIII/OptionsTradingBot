"""Connectivity check for the configured market-data + LLM providers.

Hits the REAL provider APIs using your ``.env`` keys. It is read-only and safe:
fetches a quote + option chain and runs ONE short advisory LLM call. No orders
are ever placed. Use it to confirm Alpaca + OpenAI/Claude work before using the
dashboard.

Run from the repo root:
    .venv/Scripts/python.exe infrastructure/scripts/check_providers.py [TICKER]
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

# Make the monorepo packages importable when run directly.
ROOT = Path(__file__).resolve().parents[2]
for sub in ("packages/trading-domain", "packages/risk-engine", "apps/api"):
    sys.path.insert(0, str(ROOT / sub))

from optionpilot.ai import ThesisInput  # noqa: E402
from optionpilot.config import get_settings  # noqa: E402
from optionpilot.core.providers import Providers  # noqa: E402


async def main() -> None:
    symbol = (sys.argv[1] if len(sys.argv) > 1 else "AAPL").upper()
    settings = get_settings()
    providers = Providers(settings)

    print(f"market_data_provider = {settings.market_data_provider}  -> {type(providers.market_data).__name__}")
    print(f"llm_provider         = {settings.llm_provider}  -> {type(providers.llm).__name__}")
    print("-" * 60)

    # --- market data (read-only) ---
    try:
        quote = await providers.market_data.get_underlying_quote(symbol)
        print(f"[OK]   {symbol} underlying: price={quote.price} bid={quote.bid} ask={quote.ask} @ {quote.timestamp}")
        chain = await providers.market_data.get_option_chain(
            symbol, date.today() + timedelta(days=1), date.today() + timedelta(days=45)
        )
        sample = chain[len(chain) // 2] if chain else None
        print(f"[OK]   option chain: {len(chain)} contracts")
        if sample is not None:
            print(
                f"       sample {sample.option_symbol}: mid={sample.midpoint} "
                f"delta={sample.delta} iv={sample.implied_volatility} oi={sample.open_interest}"
            )
        if not chain:
            print("[WARN] empty chain — market closed, no options data on this plan, or bad symbol")
    except Exception as exc:  # noqa: BLE001 - diagnostic
        print(f"[FAIL] market data: {type(exc).__name__}: {exc}")
        print("       -> check ALPACA_API_KEY/SECRET, data plan, and that you're using PAPER keys")

    print("-" * 60)

    # --- LLM (one short advisory call) ---
    thesis = await providers.llm.build_thesis(
        ThesisInput(
            ticker=symbol,
            direction="BULLISH",
            confidence=0.7,
            expected_move_pct=0.05,
            catalyst_headline="connectivity check",
            catalyst_score=80,
            supporting_points=["return_5d: +0.030"],
            contradictory_points=["rsi_centered: -0.100"],
            model_contributions={"return_5d": 0.18, "price_vs_sma20": 0.16},
        )
    )
    print(f"[LLM]  thesis summary:\n       {thesis.summary}")
    print(
        "       NOTE: if this reads like a fixed template, the LLM call fell back to the "
        "deterministic stub.\n       Check the api logs for 'openai_llm_error'/'claude_llm_error', "
        "your key, model name, and credits."
    )


if __name__ == "__main__":
    asyncio.run(main())
