# News-Source Policy

OptionPilot evaluates evidence, not headlines. It uses **source tiers**, a
**verification rule**, and separates **when an event happened** from **when it was
published** and **when we detected it**.

## Source tiers (§9.1)

| Tier | Meaning | Examples |
| --- | --- | --- |
| **Tier 1** | Primary evidence | SEC filings, official IR announcements, government contract DBs, court filings, regulatory/FDA announcements, earnings reports |
| **Tier 2** | High-quality independent reporting | established financial news orgs with editorial standards |
| **Tier 3** | Secondary analysis | industry publications, analyst research, trade press |
| **Tier 4** | Unverified | social media, Reddit, YouTube/TikTok claims, anonymous newsletters, stock-promotion sites |

**Tier 4 can create a research lead but never independently justifies a trade.**

## Verification rule (§9.2)

A news-driven trade normally requires either:

- **one Tier-1 primary source + one independent Tier-2 confirmation**, or
- **two independent Tier-2 sources**.

A direct official filing can be sufficient on its own, but the agent still searches
for contradictory evidence and whether the event was already expected/priced in.
Implemented in [`optionpilot/news_intelligence/verification.py`](../apps/api/optionpilot/news_intelligence/verification.py).

## Avoiding headline-only reasoning (§9.3)

Each opportunity considers: is the event real and finalized (vs. rumored)? when did
it actually happen and when was it first public? is the company a **direct
beneficiary** or merely industry-adjacent? how material vs. revenue/market cap? did
the stock already react? are there contradictory facts? is IV already elevated?
does the option expire after the catalyst? is there enough option liquidity?

## Event dates (§9.4)

Three distinct timestamps are stored on every event:
`event_occurred_at`, `first_published_at`, `first_detected_at`. An article today may
describe an event from days earlier — freshness scoring uses the *public* time.

## Legal & licensing (§9.5)

- No scraping of restricted sources; respect robots.txt, API limits, and licensing.
- Prefer official feeds and primary sources; user-provided URLs are allowed.
- Store **links, metadata, and summaries** — not long copyrighted article text.

## Catalyst scoring (§10)

A 0–100 score across six components (max): evidence 25, materiality 20, directional
clarity 15, freshness/reaction 15, options quality 15, model agreement 10. Defaults:

- **Paper:** total ≥ 75, evidence ≥ 20, options quality ≥ 10
- **Live:** total ≥ 85, evidence ≥ 20, options quality ≥ 12

The system supports `WATCH` and `NO_TRADE` and never forces a call/put. See
[`optionpilot/news_intelligence/catalyst.py`](../apps/api/optionpilot/news_intelligence/catalyst.py).
