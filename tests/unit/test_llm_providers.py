"""Unit tests for the swappable LLM provider layer (advisory only, spec §2.3).

These never hit the network: the network providers short-circuit to the
deterministic fallback when no API key is configured.
"""

from __future__ import annotations

from optionpilot.ai import (
    ClaudeLLMProvider,
    DeterministicLLMProvider,
    OpenAILLMProvider,
    ThesisInput,
    get_llm_provider,
)
from optionpilot.config import Settings

THESIS = ThesisInput(
    ticker="AAPL",
    direction="BULLISH",
    confidence=0.72,
    expected_move_pct=0.05,
    catalyst_headline="New product cycle",
    catalyst_score=78,
    supporting_points=["return_5d: +0.030", "price_vs_sma20: +0.020"],
    contradictory_points=["rsi_centered: -0.100"],
    model_contributions={"return_5d": 0.18, "price_vs_sma20": 0.16, "rsi_centered": -0.10},
)


def test_factory_defaults_to_deterministic() -> None:
    provider = get_llm_provider(Settings(llm_provider="deterministic"))
    assert isinstance(provider, DeterministicLLMProvider)
    assert provider.name == "deterministic"


def test_factory_selects_claude_when_configured() -> None:
    provider = get_llm_provider(Settings(llm_provider="claude", anthropic_api_key="sk-test"))
    assert isinstance(provider, ClaudeLLMProvider)
    assert provider.name == "claude"
    assert provider._model == "claude-opus-4-8"  # default model id (spec/skill default)


def test_factory_selects_openai_when_configured() -> None:
    provider = get_llm_provider(
        Settings(llm_provider="openai", openai_api_key="sk-test", openai_model="gpt-4o")
    )
    assert isinstance(provider, OpenAILLMProvider)
    assert provider.name == "openai"


async def test_deterministic_thesis_is_reproducible() -> None:
    provider = DeterministicLLMProvider()
    a = await provider.build_thesis(THESIS)
    b = await provider.build_thesis(THESIS)
    assert a == b
    assert "AAPL" in a.summary
    assert "not a guarantee of profit" in a.summary
    assert a.supporting and a.contradictory


async def test_claude_provider_falls_back_without_key() -> None:
    # No API key -> _ensure_client returns None -> deterministic fallback. No network.
    provider = ClaudeLLMProvider(api_key="")
    thesis = await provider.build_thesis(THESIS)
    assert "AAPL" in thesis.summary  # deterministic content
    assert await provider.explain_rejection(["stale quote", "wide spread"])


async def test_openai_provider_falls_back_without_key() -> None:
    provider = OpenAILLMProvider(api_key="")
    thesis = await provider.build_thesis(THESIS)
    assert "AAPL" in thesis.summary
    rejection = await provider.explain_rejection([])
    assert "No blocking issues" in rejection


def test_switching_provider_is_config_only() -> None:
    # The same call site works regardless of provider — only Settings changes.
    for cfg in (
        Settings(),
        Settings(llm_provider="claude", anthropic_api_key="k"),
        Settings(llm_provider="openai", openai_api_key="k"),
    ):
        provider = get_llm_provider(cfg)
        assert hasattr(provider, "build_thesis")
