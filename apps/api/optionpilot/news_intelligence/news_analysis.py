"""News-driven catalyst analysis (spec §9, §10).

Pulls recent news for a ticker, classifies the catalyst (LLM when available, with
a deterministic keyword fallback), applies the source-tier verification rule, and
returns a :class:`NewsContext` that the signal engine uses to drive direction and
the catalyst score. Honest about uncertainty; never fabricates a catalyst.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

import structlog

from trading_domain.enums import EventType, SignalDirection, VerificationStatus

from ..ai.llm import LLMProvider
from .catalyst import MaterialityLevel, score_evidence
from .sources import (
    NewsArticle,
    NewsProvider,
    build_source_signals,
    classify_event_keywords,
)
from .verification import verify_sources

log = structlog.get_logger()

# Materiality levels strong enough for news to *drive* the traded direction.
_MATERIAL_ENOUGH = {
    MaterialityLevel.MODERATE,
    MaterialityLevel.MEANINGFUL,
    MaterialityLevel.TRANSFORMATIVE,
}


def blend_direction(
    momentum_direction: SignalDirection,
    momentum_confidence: float,
    news: NewsContext,
    requested_direction: str,
) -> tuple[SignalDirection, float, str]:
    """Decide the traded direction + confidence and which source drove it.

    Priority: explicit user request > a material, directional news catalyst >
    the momentum model. When news leads, confidence is scaled by evidence
    quality (Tier-1 primary / multiple Tier-2 → higher) and nudged by whether
    momentum agrees. Honest: weakly-sourced catalysts produce low confidence.
    """
    req = (requested_direction or "AI_DECIDES").upper()
    if req in ("BULLISH", "BEARISH"):
        desired = SignalDirection.BULLISH if req == "BULLISH" else SignalDirection.BEARISH
        conf = momentum_confidence if desired == momentum_direction else momentum_confidence * 0.5
        return desired, round(max(conf, 0.10), 4), "user"
    if (
        news.direction != SignalDirection.NEUTRAL
        and news.materiality in _MATERIAL_ENOUGH
        and news.article_count > 0
    ):
        evidence = score_evidence(news.source_signals)  # 0..25
        if evidence >= 20:
            base = 0.62
        elif evidence >= 15:
            base = 0.48
        elif evidence >= 5:
            base = 0.36
        else:
            base = 0.28
        agrees = news.direction == momentum_direction
        conf = base + (0.15 if agrees else -0.08) + momentum_confidence * 0.15
        return news.direction, round(max(0.10, min(conf, 0.95)), 4), "news"
    return momentum_direction, round(momentum_confidence, 4), "momentum"


@dataclass
class NewsContext:
    direction: SignalDirection
    event_type: EventType
    materiality: MaterialityLevel
    primary_headline: str | None
    event_date: date | None
    hours_since_public: float
    is_tradable: bool
    verification_status: VerificationStatus
    has_contradictions: bool
    article_count: int
    rationale: str
    articles: list[NewsArticle] = field(default_factory=list)
    source_signals: list = field(default_factory=list)

    @staticmethod
    def empty() -> NewsContext:
        return NewsContext(
            direction=SignalDirection.NEUTRAL,
            event_type=EventType.OTHER,
            materiality=MaterialityLevel.NONE,
            primary_headline=None,
            event_date=None,
            hours_since_public=9999.0,
            is_tradable=False,
            verification_status=VerificationStatus.UNVERIFIED,
            has_contradictions=False,
            article_count=0,
            rationale="No recent news found for this ticker.",
        )


_NEWS_SYSTEM = (
    "You are a financial news analyst. From the given recent headlines for one "
    "ticker, identify the single most important tradable catalyst. Be skeptical: "
    "consider whether the move is already priced in. Output ONLY compact JSON, no prose."
)


def _classification_prompt(ticker: str, articles: list[NewsArticle]) -> str:
    lines = "\n".join(f"{i + 1}. [{a.source}] {a.headline}" for i, a in enumerate(articles[:15]))
    return (
        f"Ticker: {ticker}\nRecent headlines:\n{lines}\n\n"
        'Return JSON exactly: {"direction":"BULLISH|BEARISH|NEUTRAL",'
        '"event_type":"EARNINGS|MERGER_ACQUISITION|FDA_DECISION|ANALYST_ACTION|LAWSUIT|'
        "REGULATORY_ACTION|PRODUCT_LAUNCH|GUIDANCE_CHANGE|GOVERNMENT_CONTRACT|"
        'EXECUTIVE_CHANGE|PARTNERSHIP|OTHER",'
        '"materiality":"TRANSFORMATIVE|MEANINGFUL|MODERATE|SMALL|NONE",'
        '"primary_headline":"the most important headline verbatim",'
        '"event_date":"YYYY-MM-DD or null if no clear future date",'
        '"rationale":"one sentence, mention if likely already priced in"}'
    )


def _coerce(
    cls_json: dict, fallback
) -> tuple[SignalDirection, EventType, MaterialityLevel, str, date | None, str]:
    try:
        direction = SignalDirection(cls_json["direction"].upper())
    except (KeyError, ValueError, AttributeError):
        direction = fallback.direction
    try:
        event_type = EventType(cls_json["event_type"].upper())
    except (KeyError, ValueError, AttributeError):
        event_type = fallback.event_type
    try:
        materiality = MaterialityLevel(cls_json["materiality"].upper())
    except (KeyError, ValueError, AttributeError):
        materiality = fallback.materiality
    headline = cls_json.get("primary_headline") or fallback.primary_headline
    rationale = cls_json.get("rationale") or "Classified from recent headlines."
    event_date: date | None = None
    raw_date = cls_json.get("event_date")
    if raw_date and isinstance(raw_date, str) and raw_date.lower() != "null":
        try:
            event_date = date.fromisoformat(raw_date[:10])
        except ValueError:
            event_date = None
    return direction, event_type, materiality, headline, event_date, rationale


async def analyze_news(
    llm: LLMProvider,
    news_provider: NewsProvider,
    ticker: str,
    *,
    lookback_days: int = 14,
    max_articles: int = 30,
    now: datetime | None = None,
) -> NewsContext:
    now = now or datetime.now(UTC)
    articles = await news_provider.get_news(ticker, limit=max_articles)
    # Keep only reasonably recent items.
    cutoff = now.timestamp() - lookback_days * 86400
    articles = [a for a in articles if a.published_at.timestamp() >= cutoff]
    if not articles:
        return NewsContext.empty()

    source_signals = build_source_signals(articles)
    verification = verify_sources(source_signals)

    # Deterministic keyword read is always computed (and is the fallback).
    kw = classify_event_keywords(articles)

    # LLM enrichment (optional). complete() returns None on the deterministic
    # provider or any error -> we keep the keyword classification.
    direction = kw.direction
    event_type = kw.event_type
    materiality = kw.materiality
    headline = kw.primary_headline
    event_date: date | None = None
    rationale = "Keyword classification of recent headlines."
    raw = await llm.complete(_NEWS_SYSTEM, _classification_prompt(ticker, articles))
    if raw:
        try:
            text = (
                raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            )
            parsed = json.loads(text)
            direction, event_type, materiality, headline, event_date, rationale = _coerce(
                parsed, kw
            )
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            log.warning("news_llm_parse_failed", error=str(exc))

    most_recent = max(articles, key=lambda a: a.published_at)
    hours_since = max((now - most_recent.published_at).total_seconds() / 3600.0, 0.0)

    return NewsContext(
        direction=direction,
        event_type=event_type,
        materiality=materiality,
        primary_headline=headline,
        event_date=event_date,
        hours_since_public=hours_since,
        is_tradable=verification.is_tradable,
        verification_status=verification.status,
        has_contradictions=verification.has_contradictions,
        article_count=len(articles),
        rationale=rationale,
        articles=articles,
        source_signals=source_signals,
    )
