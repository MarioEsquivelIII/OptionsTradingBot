"""Unit tests for news sourcing: parsing, tiering, and keyword classification.

All pure — no network. The live providers are exercised via the running stack.
"""

from __future__ import annotations

from datetime import UTC, datetime

from optionpilot.news_intelligence.sources import (
    NewsArticle,
    build_source_signals,
    classify_event_keywords,
    classify_source_tier,
    parse_alpaca_news,
    parse_google_news_rss,
)
from trading_domain.enums import EventType, SignalDirection, SourceTier


def _article(headline: str, source: str = "Reuters", summary: str = "") -> NewsArticle:
    return NewsArticle(
        headline=headline,
        summary=summary,
        url=f"https://example.com/{abs(hash(headline))}",
        source=source,
        symbols=["AAPL"],
        published_at=datetime(2026, 6, 23, tzinfo=UTC),
    )


# --- source tiering -------------------------------------------------------
def test_source_tiering() -> None:
    assert classify_source_tier("SEC") == SourceTier.TIER_1
    assert classify_source_tier("Business Wire") == SourceTier.TIER_1
    assert classify_source_tier("Reuters") == SourceTier.TIER_2
    assert classify_source_tier("Benzinga") == SourceTier.TIER_2
    assert classify_source_tier("Yahoo Finance") == SourceTier.TIER_3
    assert classify_source_tier("SomeRandomBlog") == SourceTier.TIER_4
    assert classify_source_tier("") == SourceTier.TIER_4


def test_build_source_signals_marks_independence_and_primary() -> None:
    arts = [_article("a", "SEC"), _article("b", "Reuters"), _article("c", "Reuters")]
    sigs = build_source_signals(arts)
    assert sigs[0].tier == SourceTier.TIER_1 and sigs[0].is_primary
    assert sigs[1].tier == SourceTier.TIER_2 and sigs[1].independent
    assert sigs[2].independent is False  # second Reuters is not independent


# --- keyword classification ----------------------------------------------
def test_keyword_classifier_bullish() -> None:
    arts = [
        _article("Company beats earnings, surges on strong guidance", "Reuters"),
        _article("Analyst upgrade: price target raised", "Benzinga"),
    ]
    c = classify_event_keywords(arts)
    assert c.direction == SignalDirection.BULLISH
    assert c.bullish_hits > c.bearish_hits


def test_keyword_classifier_bearish_and_event_type() -> None:
    arts = [_article("Stock plunges after SEC investigation and lawsuit filed", "Reuters")]
    c = classify_event_keywords(arts)
    assert c.direction == SignalDirection.BEARISH
    assert c.event_type in (EventType.REGULATORY_ACTION, EventType.LAWSUIT)


def test_keyword_classifier_neutral_when_no_signal() -> None:
    c = classify_event_keywords([_article("Company to present at conference", "Yahoo Finance")])
    assert c.direction == SignalDirection.NEUTRAL


# --- provider response parsers --------------------------------------------
def test_parse_alpaca_news() -> None:
    payload = {
        "news": [
            {
                "id": 123,
                "headline": "AAPL announces record iPhone sales",
                "summary": "Strong demand...",
                "source": "Benzinga",
                "url": "https://example.com/a",
                "symbols": ["AAPL"],
                "created_at": "2026-06-23T14:00:00Z",
            }
        ]
    }
    arts = parse_alpaca_news(payload)
    assert len(arts) == 1
    assert arts[0].headline.startswith("AAPL announces")
    assert arts[0].source == "Benzinga"
    assert arts[0].symbols == ["AAPL"]
    assert arts[0].published_at.year == 2026


def test_parse_google_news_rss() -> None:
    xml = """<?xml version='1.0'?>
    <rss version='2.0'><channel>
      <item>
        <title>NVDA rallies on AI demand - Reuters</title>
        <link>https://news.google.com/x</link>
        <pubDate>Mon, 23 Jun 2026 14:00:00 GMT</pubDate>
        <source url="https://reuters.com">Reuters</source>
      </item>
      <item>
        <title>Analysts lift NVDA target - CNBC</title>
        <link>https://news.google.com/y</link>
        <pubDate>Mon, 23 Jun 2026 13:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""
    arts = parse_google_news_rss(xml, "NVDA")
    assert len(arts) == 2
    assert arts[0].source == "Reuters" and arts[0].symbols == ["NVDA"]
    # no <source> element -> publisher parsed from the "Headline - Publisher" title
    assert arts[1].source == "CNBC" and arts[1].headline == "Analysts lift NVDA target"


def test_parse_google_news_rss_handles_garbage() -> None:
    assert parse_google_news_rss("not xml at all", "AAPL") == []


# --- analyze_news orchestration (stub provider, deterministic LLM, no network) ---
class _StubNews:
    name = "stub"

    def __init__(self, articles: list[NewsArticle]) -> None:
        self._articles = articles

    async def get_news(self, symbol: str, *, limit: int = 30) -> list[NewsArticle]:
        return self._articles


async def test_analyze_news_bullish_tradable() -> None:
    from optionpilot.ai import DeterministicLLMProvider
    from optionpilot.news_intelligence import analyze_news

    articles = [
        _article("Company beats earnings and surges; record results", "Reuters"),
        _article("Strong guidance raised; analyst upgrade", "Bloomberg"),
    ]
    ctx = await analyze_news(
        DeterministicLLMProvider(),
        _StubNews(articles),
        "AAPL",
        now=datetime(2026, 6, 23, 12, tzinfo=UTC),
    )
    assert ctx.article_count == 2
    assert ctx.direction == SignalDirection.BULLISH
    # two independent Tier-2 sources (Reuters + Bloomberg) satisfy the §9.2 rule
    assert ctx.is_tradable is True


async def test_analyze_news_empty_is_untradable() -> None:
    from optionpilot.ai import DeterministicLLMProvider
    from optionpilot.news_intelligence import analyze_news

    ctx = await analyze_news(DeterministicLLMProvider(), _StubNews([]), "ZZZ")
    assert ctx.article_count == 0
    assert ctx.is_tradable is False
    assert ctx.direction == SignalDirection.NEUTRAL


# --- direction blending (news-centered) -----------------------------------
def _news(direction, materiality, tiers, article_count=2):
    from optionpilot.news_intelligence import NewsContext, SourceSignal

    sigs = [SourceSignal(t, is_primary=(t == SourceTier.TIER_1), independent=True) for t in tiers]
    return NewsContext(
        direction=direction,
        event_type=EventType.EARNINGS,
        materiality=materiality,
        primary_headline="h",
        event_date=None,
        hours_since_public=5.0,
        is_tradable=True,
        verification_status=None,  # not used by blend_direction
        has_contradictions=False,
        article_count=article_count,
        rationale="r",
        articles=[],
        source_signals=sigs,
    )


def test_blend_user_direction_wins() -> None:
    from optionpilot.news_intelligence import MaterialityLevel, blend_direction

    news = _news(SignalDirection.BEARISH, MaterialityLevel.MEANINGFUL, [SourceTier.TIER_2])
    d, _conf, src = blend_direction(SignalDirection.BEARISH, 0.3, news, "BULLISH")
    assert src == "user" and d == SignalDirection.BULLISH


def test_blend_material_news_drives_direction() -> None:
    from optionpilot.news_intelligence import MaterialityLevel, blend_direction

    # Two independent Tier-2 sources + meaningful bullish catalyst -> news leads.
    news = _news(
        SignalDirection.BULLISH,
        MaterialityLevel.MEANINGFUL,
        [SourceTier.TIER_2, SourceTier.TIER_2],
    )
    d, conf, src = blend_direction(SignalDirection.BEARISH, 0.3, news, "AI_DECIDES")
    assert src == "news" and d == SignalDirection.BULLISH
    assert 0.1 <= conf <= 0.95


def test_blend_falls_back_to_momentum_without_material_news() -> None:
    from optionpilot.news_intelligence import MaterialityLevel, NewsContext, blend_direction

    d, _conf, src = blend_direction(
        SignalDirection.BEARISH, 0.42, NewsContext.empty(), "AI_DECIDES"
    )
    assert src == "momentum" and d == SignalDirection.BEARISH
    # weak/no catalyst (Tier-4 only, small materiality) also defers to momentum
    weak = _news(SignalDirection.BULLISH, MaterialityLevel.SMALL, [SourceTier.TIER_4])
    _d2, _, src2 = blend_direction(SignalDirection.BEARISH, 0.42, weak, "AI_DECIDES")
    assert src2 == "momentum"
