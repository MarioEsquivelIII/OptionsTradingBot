"""News sourcing: providers + normalisation + source tiering (spec §9).

Providers (all return a normalised :class:`NewsArticle`):
* :class:`AlpacaNewsProvider` — Alpaca's news API (uses your key). Aggregates
  many publishers; each article carries the affected ``symbols``. We store
  headline/summary/link + metadata only, never full article text (spec §9.5).
* :class:`SecEdgarNewsProvider` — recent material SEC filings as Tier-1 sources.
* :class:`MultiSourceNewsProvider` — merges + de-duplicates across providers.

Source tiering (§9.1) maps the publisher to Tier 1–4. Pure functions
(``classify_source_tier``, ``classify_event_keywords``, ``build_source_signals``)
are unit-tested without network.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

import httpx
import structlog

from trading_domain.enums import EventType, SignalDirection, SourceTier

from .catalyst import MaterialityLevel, SourceSignal

log = structlog.get_logger()


@dataclass(frozen=True)
class NewsArticle:
    headline: str
    summary: str
    url: str
    source: str  # publisher/author
    symbols: list[str]
    published_at: datetime
    article_id: str = ""


# --------------------------------------------------------------------------- #
# Source tiering (§9.1)
# --------------------------------------------------------------------------- #
# Tier 1 = primary/official (filings, company PR wires, regulators).
_TIER1 = {
    "sec",
    "sec.gov",
    "edgar",
    "business wire",
    "businesswire",
    "globenewswire",
    "globe newswire",
    "pr newswire",
    "prnewswire",
    "accesswire",
    "company",
}
# Tier 2 = high-quality independent reporting / major wires.
_TIER2 = {
    "reuters",
    "bloomberg",
    "associated press",
    "ap",
    "the wall street journal",
    "wall street journal",
    "wsj",
    "financial times",
    "ft",
    "cnbc",
    "barron's",
    "barrons",
    "marketwatch",
    "the new york times",
    "dow jones",
    "benzinga",
}
# Tier 3 = secondary analysis / aggregators / trade press.
_TIER3 = {
    "yahoo",
    "yahoo finance",
    "seeking alpha",
    "the motley fool",
    "motley fool",
    "investorplace",
    "zacks",
    "thestreet",
    "investing.com",
    "forbes",
    "businessinsider",
    "business insider",
}
# Everything else (blogs, social, unknown) -> Tier 4.


def classify_source_tier(publisher: str) -> SourceTier:
    p = (publisher or "").strip().lower()
    if not p:
        return SourceTier.TIER_4
    if any(k in p for k in _TIER1):
        return SourceTier.TIER_1
    if any(k in p for k in _TIER2):
        return SourceTier.TIER_2
    if any(k in p for k in _TIER3):
        return SourceTier.TIER_3
    return SourceTier.TIER_4


def build_source_signals(articles: list[NewsArticle]) -> list[SourceSignal]:
    """Turn articles into catalyst :class:`SourceSignal`s, deduped per publisher.

    Independence is approximated as distinct publishers; Tier-1 sources are
    treated as primary. Feeds the §9.2 verification rule and §10 evidence score.
    """
    seen_publishers: set[str] = set()
    signals: list[SourceSignal] = []
    for a in articles:
        tier = classify_source_tier(a.source)
        publisher_key = a.source.strip().lower()
        independent = publisher_key not in seen_publishers
        seen_publishers.add(publisher_key)
        signals.append(
            SourceSignal(
                tier=tier,
                is_primary=(tier == SourceTier.TIER_1),
                independent=independent,
            )
        )
    return signals


# --------------------------------------------------------------------------- #
# Deterministic keyword event classification (LLM-free fallback)
# --------------------------------------------------------------------------- #
_BULLISH_KW = {
    "beats",
    "surges",
    "soars",
    "jumps",
    "rallies",
    "upgrade",
    "upgraded",
    "raises",
    "record",
    "approval",
    "approved",
    "wins",
    "awarded",
    "partnership",
    "acquire",
    "acquisition",
    "buyback",
    "guidance raise",
    "outperform",
    "breakthrough",
    "launch",
    "expands",
    "tops estimates",
}
_BEARISH_KW = {
    "misses",
    "plunges",
    "falls",
    "drops",
    "tumbles",
    "downgrade",
    "downgraded",
    "cuts",
    "recall",
    "lawsuit",
    "investigation",
    "probe",
    "fraud",
    "bankruptcy",
    "warning",
    "halt",
    "delay",
    "delayed",
    "layoffs",
    "guidance cut",
    "underperform",
    "data breach",
    "decline",
}
_EVENT_KW: list[tuple[EventType, tuple[str, ...]]] = [
    (EventType.EARNINGS, ("earnings", "eps", "quarterly results", "tops estimates", "misses")),
    (EventType.MERGER_ACQUISITION, ("acquire", "acquisition", "merger", "buyout", "takeover")),
    (EventType.FDA_DECISION, ("fda", "approval", "phase 3", "clinical")),
    (EventType.ANALYST_ACTION, ("upgrade", "downgrade", "price target", "initiated")),
    (EventType.LAWSUIT, ("lawsuit", "sued", "litigation", "settlement")),
    (EventType.REGULATORY_ACTION, ("sec", "regulator", "antitrust", "probe", "investigation")),
    (EventType.PRODUCT_LAUNCH, ("launch", "unveils", "releases", "debut")),
    (EventType.GUIDANCE_CHANGE, ("guidance", "forecast", "outlook")),
    (EventType.GOVERNMENT_CONTRACT, ("contract", "awarded", "procurement", "defense deal")),
    (EventType.EXECUTIVE_CHANGE, ("ceo", "cfo", "resign", "appoints", "steps down")),
]


@dataclass(frozen=True)
class KeywordClassification:
    direction: SignalDirection
    event_type: EventType
    materiality: MaterialityLevel
    primary_headline: str
    bullish_hits: int
    bearish_hits: int


def classify_event_keywords(articles: list[NewsArticle]) -> KeywordClassification:
    """Rule-based catalyst read over headlines+summaries (no LLM)."""
    bull = bear = 0
    event_type = EventType.OTHER
    primary = articles[0].headline if articles else ""
    for a in articles:
        text = f"{a.headline} {a.summary}".lower()
        bull += sum(1 for kw in _BULLISH_KW if kw in text)
        bear += sum(1 for kw in _BEARISH_KW if kw in text)
        if event_type == EventType.OTHER:
            for et, kws in _EVENT_KW:
                if any(kw in text for kw in kws):
                    event_type = et
                    primary = a.headline
                    break
    if bull > bear:
        direction = SignalDirection.BULLISH
    elif bear > bull:
        direction = SignalDirection.BEARISH
    else:
        direction = SignalDirection.NEUTRAL
    total = bull + bear
    materiality = (
        MaterialityLevel.MEANINGFUL
        if total >= 4
        else MaterialityLevel.MODERATE
        if total >= 2
        else MaterialityLevel.SMALL
        if total >= 1
        else MaterialityLevel.NONE
    )
    return KeywordClassification(direction, event_type, materiality, primary, bull, bear)


# --------------------------------------------------------------------------- #
# Providers
# --------------------------------------------------------------------------- #
def _parse_rfc3339(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(UTC)
    text = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return datetime.now(UTC)


def parse_alpaca_news(payload: dict) -> list[NewsArticle]:
    out: list[NewsArticle] = []
    for n in payload.get("news", []):
        out.append(
            NewsArticle(
                headline=n.get("headline", ""),
                summary=(n.get("summary") or "")[:600],
                url=n.get("url", ""),
                source=n.get("source") or n.get("author") or "",
                symbols=list(n.get("symbols") or []),
                published_at=_parse_rfc3339(n.get("created_at") or n.get("updated_at")),
                article_id=str(n.get("id", "")),
            )
        )
    return out


def parse_google_news_rss(xml_text: str, symbol: str) -> list[NewsArticle]:
    """Parse a Google News search RSS feed (headline + publisher + link).

    Google News aggregates many independent publishers (Reuters, CNBC, Bloomberg,
    Yahoo, etc.), so a single query yields several distinct sources per ticker. We
    keep headline/link/publisher metadata only — never full article text (§9.5).
    """
    out: list[NewsArticle] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out
    from email.utils import parsedate_to_datetime

    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        publisher = (item.findtext("source") or "").strip()
        # Google often formats the title as "Headline - Publisher".
        if not publisher and " - " in title:
            title, publisher = title.rsplit(" - ", 1)
        pub = item.findtext("pubDate")
        try:
            published = parsedate_to_datetime(pub) if pub else datetime.now(UTC)
            if published.tzinfo is None:
                published = published.replace(tzinfo=UTC)
        except (TypeError, ValueError):
            published = datetime.now(UTC)
        if title.strip():
            out.append(
                NewsArticle(
                    headline=title.strip(),
                    summary="",
                    url=link,
                    source=publisher.strip() or "Google News",
                    symbols=[symbol.upper()],
                    published_at=published,
                )
            )
    return out


# --- SEC EDGAR (Tier-1 primary filings) ---------------------------------------
_SEC_UA = "OptionPilot/0.1 research (contact: optionpilot@example.com)"
_SEC_MATERIAL_FORMS = {
    "8-K", "8-K/A", "10-Q", "10-K", "S-1", "424B5", "424B4", "425", "6-K",
    "SC 13D", "SC 13D/A", "DEFM14A", "20-F", "SC TO-T", "SC 14D9",
}


def parse_company_tickers(payload: dict) -> dict[str, int]:
    """Map TICKER -> CIK from SEC's company_tickers.json."""
    out: dict[str, int] = {}
    for row in payload.values() if isinstance(payload, dict) else []:
        try:
            out[str(row["ticker"]).upper()] = int(row["cik_str"])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def parse_sec_submissions(payload: dict, symbol: str, cutoff: datetime) -> list[NewsArticle]:
    """Turn recent material SEC filings into Tier-1 NewsArticles."""
    recent = (payload.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    dates = recent.get("filingDate") or []
    descs = recent.get("primaryDocDescription") or []
    accns = recent.get("accessionNumber") or []
    prims = recent.get("primaryDocument") or []
    cik = payload.get("cik") or ""
    out: list[NewsArticle] = []
    for i, form in enumerate(forms):
        if form not in _SEC_MATERIAL_FORMS:
            continue
        try:
            published = datetime.fromisoformat(dates[i]).replace(tzinfo=UTC)
        except (ValueError, IndexError):
            continue
        if published.timestamp() < cutoff.timestamp():
            continue
        desc = descs[i] if i < len(descs) else ""
        accn = accns[i].replace("-", "") if i < len(accns) else ""
        doc = prims[i] if i < len(prims) else ""
        if cik and accn and doc:
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accn}/{doc}"
        else:
            url = f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}"
        headline = f"SEC {form} filing" + (f": {desc}" if desc else "")
        out.append(
            NewsArticle(
                headline=headline,
                summary=desc,
                url=url,
                source="SEC EDGAR",
                symbols=[symbol.upper()],
                published_at=published,
            )
        )
    return out


_CIK_CACHE: dict[str, int] = {}


@runtime_checkable
class NewsProvider(Protocol):
    name: str

    async def get_news(self, symbol: str, *, limit: int = 30) -> list[NewsArticle]: ...


class AlpacaNewsProvider:
    name = "alpaca-news"

    def __init__(self, settings: Any) -> None:
        self._base = settings.alpaca_data_base_url.rstrip("/")
        self._headers = {
            "APCA-API-KEY-ID": settings.alpaca_api_key,
            "APCA-API-SECRET-KEY": settings.alpaca_api_secret,
            "accept": "application/json",
        }

    async def get_news(self, symbol: str, *, limit: int = 30) -> list[NewsArticle]:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(15.0), headers=self._headers) as c:
                resp = await c.get(
                    f"{self._base}/v1beta1/news",
                    params={"symbols": symbol.upper(), "limit": min(limit, 50), "sort": "desc"},
                )
                resp.raise_for_status()
                return parse_alpaca_news(resp.json())
        except Exception as exc:
            log.warning("alpaca_news_error", error=str(exc), symbol=symbol)
            return []


class GoogleNewsRSSProvider:
    """Google News search RSS — a broad, free aggregator across many publishers."""

    name = "google-news"
    _UA = "Mozilla/5.0 (compatible; OptionPilot/0.1)"

    async def get_news(self, symbol: str, *, limit: int = 30) -> list[NewsArticle]:
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(15.0),
                follow_redirects=True,
                headers={"User-Agent": self._UA},
            ) as c:
                resp = await c.get(
                    "https://news.google.com/rss/search",
                    params={
                        "q": f"{symbol.upper()} stock when:14d",
                        "hl": "en-US",
                        "gl": "US",
                        "ceid": "US:en",
                    },
                )
                resp.raise_for_status()
                return parse_google_news_rss(resp.text, symbol)[:limit]
        except Exception as exc:
            log.warning("google_news_error", error=str(exc), symbol=symbol)
            return []


class SecEdgarNewsProvider:
    """Recent SEC filings as Tier-1 primary sources (official, free, no key)."""

    name = "sec-edgar"

    def __init__(self, lookback_days: int = 14) -> None:
        self._lookback_days = lookback_days
        self._headers = {"User-Agent": _SEC_UA, "Accept-Encoding": "gzip, deflate"}

    async def _cik_for(self, client: httpx.AsyncClient, symbol: str) -> int | None:
        global _CIK_CACHE
        if not _CIK_CACHE:
            try:
                r = await client.get("https://www.sec.gov/files/company_tickers.json")
                r.raise_for_status()
                _CIK_CACHE = parse_company_tickers(r.json())
            except Exception as exc:
                log.warning("sec_tickers_error", error=str(exc))
                return None
        return _CIK_CACHE.get(symbol.upper())

    async def get_news(self, symbol: str, *, limit: int = 30) -> list[NewsArticle]:
        from datetime import timedelta

        cutoff = datetime.now(UTC) - timedelta(days=self._lookback_days)
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(15.0), headers=self._headers) as c:
                cik = await self._cik_for(c, symbol)
                if cik is None:
                    return []
                r = await c.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
                r.raise_for_status()
                return parse_sec_submissions(r.json(), symbol, cutoff)[:limit]
        except Exception as exc:
            log.warning("sec_edgar_error", error=str(exc), symbol=symbol)
            return []


class MultiSourceNewsProvider:
    name = "multi-news"

    def __init__(self, providers: list[NewsProvider]) -> None:
        self._providers = providers

    async def get_news(self, symbol: str, *, limit: int = 30) -> list[NewsArticle]:
        import asyncio

        results = await asyncio.gather(
            *(p.get_news(symbol, limit=limit) for p in self._providers), return_exceptions=True
        )
        merged: list[NewsArticle] = []
        seen: set[str] = set()
        for r in results:
            if isinstance(r, BaseException):
                continue
            for a in r:
                key = (a.url or a.headline).strip().lower()
                if key and key not in seen:
                    seen.add(key)
                    merged.append(a)
        merged.sort(key=lambda a: a.published_at, reverse=True)
        return merged[:limit]
