"""AI reasoning layer — ADVISORY ONLY (spec §2.3, §11).

The LLM/AI never controls the broker and never overrides the deterministic risk
engine. It only produces human-readable summaries, theses and rejection
explanations from already-structured, already-verified inputs.

Three providers behind one swappable :class:`LLMProvider` interface:

* ``deterministic`` — rule-based, no external calls (the keyless default).
* ``claude``        — Anthropic Claude via the official ``anthropic`` SDK.
* ``openai``        — OpenAI via the official ``openai`` SDK.
* ``qwen``          — Alibaba Qwen via its OpenAI-compatible API (reuses the
                      ``openai`` SDK against a different base URL; cheaper/free).

Switching is a config change only (``LLM_PROVIDER`` + the matching API key); no
caller changes. Both network providers **degrade gracefully**: on any error or a
missing key/SDK they fall back to the deterministic output, so the app always
works and an AI outage can never break analysis (or reach execution).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import structlog

log = structlog.get_logger()


@dataclass(frozen=True)
class ThesisInput:
    ticker: str
    direction: str
    confidence: float
    expected_move_pct: float
    catalyst_headline: str | None
    catalyst_score: int | None
    supporting_points: list[str]
    contradictory_points: list[str]
    model_contributions: dict[str, float]


@dataclass(frozen=True)
class Thesis:
    summary: str
    supporting: list[str]
    contradictory: list[str]


@runtime_checkable
class LLMProvider(Protocol):
    name: str

    async def build_thesis(self, data: ThesisInput) -> Thesis: ...

    async def explain_rejection(self, reasons: list[str]) -> str: ...

    async def summarize_event(self, headline: str, facts: list[str]) -> str: ...

    async def complete(self, system: str, prompt: str) -> str | None:
        """Generic text completion. Returns model text, or None to signal the
        caller to use its own deterministic fallback. Lets other layers (e.g.
        news classification) use any provider without coupling to its internals."""
        ...


# A system prompt that keeps the model strictly advisory and honest.
_SYSTEM_PROMPT = (
    "You are an options-trading research assistant for OptionPilot. You translate "
    "already-computed, deterministic signals into a clear, sober analytical summary. "
    "You do NOT make or change trading decisions, you do NOT predict guaranteed "
    "outcomes, and you never claim a strategy is profitable. Be concise (2-4 sentences), "
    "factual, and explicitly acknowledge uncertainty and the contradictory evidence."
)


class DeterministicLLMProvider:
    """Rule-based, fully reproducible. No network calls, no external cost."""

    name = "deterministic"

    async def build_thesis(self, data: ThesisInput) -> Thesis:
        return _deterministic_thesis(data)

    async def explain_rejection(self, reasons: list[str]) -> str:
        return _deterministic_rejection(reasons)

    async def summarize_event(self, headline: str, facts: list[str]) -> str:
        joined = " ".join(f"- {f}" for f in facts[:5])
        return f"{headline.strip()} {joined}".strip()

    async def complete(self, system: str, prompt: str) -> str | None:
        return None  # no model — caller falls back to its deterministic path


# --------------------------------------------------------------------------- #
# Deterministic fallbacks (shared by the network providers)
# --------------------------------------------------------------------------- #
def _deterministic_thesis(data: ThesisInput) -> Thesis:
    direction_word = {"BULLISH": "rise", "BEARISH": "fall"}.get(data.direction, "move")
    band = "high" if data.confidence >= 0.66 else "moderate" if data.confidence >= 0.4 else "low"
    catalyst = f' Catalyst: "{data.catalyst_headline}".' if data.catalyst_headline else ""
    top = sorted(data.model_contributions.items(), key=lambda kv: abs(kv[1]), reverse=True)[:3]
    drivers = ", ".join(f"{k} ({v:+.3f})" for k, v in top) or "no dominant driver"
    summary = (
        f"{data.ticker}: the model expects the underlying to {direction_word} "
        f"(~{data.expected_move_pct * 100:.1f}% over the horizon) with {band} confidence "
        f"({data.confidence:.0%}). Key drivers: {drivers}.{catalyst} "
        "This is a research aid, not a guarantee of profit."
    )
    supporting = list(data.supporting_points) or [
        "Momentum/trend features align with the chosen direction"
    ]
    if data.catalyst_score is not None:
        supporting.insert(0, f"Catalyst score {data.catalyst_score}/100")
    contradictory = data.contradictory_points or [
        "No strong contradicting evidence detected (absence is not confirmation)"
    ]
    return Thesis(summary=summary, supporting=supporting, contradictory=contradictory)


def _deterministic_rejection(reasons: list[str]) -> str:
    if not reasons:
        return "No blocking issues found."
    return f"This opportunity was not actioned because: {'; '.join(reasons)}."


def _thesis_prompt(data: ThesisInput) -> str:
    top = sorted(data.model_contributions.items(), key=lambda kv: abs(kv[1]), reverse=True)[:5]
    drivers = "\n".join(f"  - {k}: {v:+.4f}" for k, v in top)
    return (
        f"Write a short analytical thesis for a paper options trade.\n"
        f"Ticker: {data.ticker}\nDirection: {data.direction}\n"
        f"Model confidence: {data.confidence:.2f}\n"
        f"Expected move: {data.expected_move_pct * 100:.1f}% over the horizon\n"
        f"Catalyst headline: {data.catalyst_headline or 'none'}\n"
        f"Catalyst score: {data.catalyst_score}/100\n"
        f"Top model feature contributions:\n{drivers}\n"
        f"Supporting points: {data.supporting_points}\n"
        f"Contradictory points: {data.contradictory_points}\n\n"
        "Summarise the setup in 2-4 sentences. Do not give a buy/sell instruction; "
        "describe what the signal says and the key risk/uncertainty."
    )


class _RealLLMProvider(ABC):
    """Base for network-backed providers with deterministic fallback."""

    name = "real"

    def __init__(self) -> None:
        self._fallback = DeterministicLLMProvider()

    @abstractmethod
    async def _complete(self, system: str, prompt: str) -> str | None:
        """Return model text, or None to trigger the deterministic fallback."""

    async def complete(self, system: str, prompt: str) -> str | None:
        return await self._complete(system, prompt)

    async def build_thesis(self, data: ThesisInput) -> Thesis:
        text = await self._complete(_SYSTEM_PROMPT, _thesis_prompt(data))
        if not text:
            return _deterministic_thesis(data)
        # The model writes the human-readable narrative; supporting/contradictory
        # bullet points stay derived from the deterministic signal for consistency.
        base = _deterministic_thesis(data)
        return Thesis(
            summary=text.strip(), supporting=base.supporting, contradictory=base.contradictory
        )

    async def explain_rejection(self, reasons: list[str]) -> str:
        prompt = (
            "Explain plainly, in 1-2 sentences, why this options opportunity was not "
            f"actioned. Reasons: {reasons}. Frame avoided bad trades as good risk decisions."
        )
        text = await self._complete(_SYSTEM_PROMPT, prompt)
        return text.strip() if text else _deterministic_rejection(reasons)

    async def summarize_event(self, headline: str, facts: list[str]) -> str:
        prompt = (
            f"Summarise this event in 1-2 neutral sentences.\nHeadline: {headline}\nFacts: {facts}"
        )
        text = await self._complete(_SYSTEM_PROMPT, prompt)
        return text.strip() if text else f"{headline.strip()} " + " ".join(facts[:5])


class ClaudeLLMProvider(_RealLLMProvider):
    """Anthropic Claude via the official ``anthropic`` SDK (advisory use only)."""

    name = "claude"

    def __init__(
        self, api_key: str, model: str = "claude-opus-4-8", max_tokens: int = 1024
    ) -> None:
        super().__init__()
        self._api_key = api_key
        self._model = model
        self._max_tokens = max_tokens
        self._client = None

    def _ensure_client(self) -> object | None:
        if self._client is not None:
            return self._client
        if not self._api_key:
            return None
        try:
            from anthropic import AsyncAnthropic
        except ImportError:
            log.warning("anthropic_sdk_missing", note="pip install 'optionpilot-backend[ai]'")
            return None
        self._client = AsyncAnthropic(api_key=self._api_key)
        return self._client

    async def _complete(self, system: str, prompt: str) -> str | None:
        client = self._ensure_client()
        if client is None:
            return None
        try:
            resp = await client.messages.create(  # type: ignore[attr-defined]
                model=self._model,
                max_tokens=self._max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
            )
            return "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
        except Exception as exc:
            log.warning("claude_llm_error", error=str(exc))
            return None


class OpenAILLMProvider(_RealLLMProvider):
    """OpenAI via the official ``openai`` SDK (advisory use only)."""

    name = "openai"

    def __init__(
        self, api_key: str, model: str = "gpt-4o", base_url: str = "", max_tokens: int = 1024
    ) -> None:
        super().__init__()
        self._api_key = api_key
        self._model = model
        self._base_url = base_url
        self._max_tokens = max_tokens
        self._client = None

    def _ensure_client(self) -> object | None:
        if self._client is not None:
            return self._client
        if not self._api_key:
            return None
        try:
            from openai import AsyncOpenAI
        except ImportError:
            log.warning("openai_sdk_missing", note="pip install 'optionpilot-backend[ai]'")
            return None
        # Always pass an explicit base_url. If we passed None, the SDK falls back
        # to the OPENAI_BASE_URL env var — and an empty "" there (common from .env)
        # yields a broken base URL and "Connection error". Default to OpenAI's.
        self._client = AsyncOpenAI(
            api_key=self._api_key,
            base_url=self._base_url or "https://api.openai.com/v1",
        )
        return self._client

    async def _complete(self, system: str, prompt: str) -> str | None:
        client = self._ensure_client()
        if client is None:
            return None
        try:
            resp = await client.chat.completions.create(  # type: ignore[attr-defined]
                model=self._model,
                max_tokens=self._max_tokens,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
            )
            return resp.choices[0].message.content
        except Exception as exc:
            log.warning("openai_llm_error", error=str(exc))
            return None


class QwenLLMProvider(OpenAILLMProvider):
    """Alibaba Qwen via its OpenAI-compatible API (advisory use only).

    Qwen exposes an OpenAI-compatible endpoint, so we reuse the OpenAI client and
    just point it at DashScope's compatible-mode base URL by default. Override
    ``QWEN_BASE_URL`` for the China endpoint or a local server (e.g. Ollama at
    ``http://host.docker.internal:11434/v1``). Same graceful fallback as OpenAI.
    """

    name = "qwen"
    _DEFAULT_BASE_URL = "https://dashscope-intl.aliyun.com/compatible-mode/v1"

    def __init__(
        self, api_key: str, model: str = "qwen-plus", base_url: str = "", max_tokens: int = 1024
    ) -> None:
        super().__init__(
            api_key=api_key,
            model=model,
            base_url=base_url or self._DEFAULT_BASE_URL,
            max_tokens=max_tokens,
        )


def get_llm_provider(settings: object) -> LLMProvider:
    """Factory: select the provider from settings. Falls back to deterministic.

    ``settings`` is the application Settings object (duck-typed here to avoid a
    hard import cycle). Only the relevant keys are read.
    """
    provider = getattr(settings, "llm_provider", "deterministic")
    if provider == "claude":
        return ClaudeLLMProvider(
            api_key=getattr(settings, "anthropic_api_key", ""),
            model=getattr(settings, "anthropic_model", "claude-opus-4-8"),
        )
    if provider == "openai":
        return OpenAILLMProvider(
            api_key=getattr(settings, "openai_api_key", ""),
            model=getattr(settings, "openai_model", "gpt-4o"),
            base_url=getattr(settings, "openai_base_url", ""),
        )
    if provider == "qwen":
        return QwenLLMProvider(
            api_key=getattr(settings, "qwen_api_key", ""),
            model=getattr(settings, "qwen_model", "qwen-plus"),
            base_url=getattr(settings, "qwen_base_url", ""),
        )
    return DeterministicLLMProvider()
