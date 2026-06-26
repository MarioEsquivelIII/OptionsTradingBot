# OptionPilot

AI-assisted options **research and paper-trading** platform. OptionPilot helps you
research options opportunities, paper-trade them, evaluate performance rigorously,
and — **only after strict, explicit, multi-step safeguards pass** — consider
promotion toward real-money execution.

> **Safety first.** The app starts and stays in `PAPER` mode. Real-money execution
> is **disabled by default** and can **never be enabled silently**. The app never
> claims a strategy is guaranteed to be profitable.

The deterministic safety core, paper trading, risk engine, news/catalyst scoring,
analysis pipeline, dashboard, and readiness/promotion are implemented and tested
end-to-end.

It works two ways — **on demand** (you submit a ticker) and **automatically**: a
background scanner watches a universe of tickers for news catalysts, scores them,
and — when a setup is high-conviction *and* clears the risk engine — opens a
**paper** trade on its own, recording every outcome so it can learn which setups
actually work. News and analysis use **real sources** (Alpaca News + SEC EDGAR) and
a **swappable LLM** (OpenAI, Claude, or a **free local model via Ollama**). The
Robinhood *live* integration is an honest **mock** (see
[Status](#implemented-vs-mocked)) — the app is **paper-only** and live execution
stays disabled.

---

## Why it's paper-first (and how live execution would work)

Robinhood **Agentic Trading** (May 2026) lets you connect a **third-party AI agent**
to a dedicated agentic account over the **Model Context Protocol (MCP)**. It's
**protocol-based**, so *any* MCP-capable agent can connect — not just Robinhood's own
clients ([Robinhood docs](https://robinhood.com/us/en/support/articles/trading-with-your-agent/)).
The beta launched **equities-first**; **options** support is rolling out.

So a live path is real, and OptionPilot is built for it. The integration is a single
adapter: our backend acts as an **MCP client** to Robinhood's MCP server
(`https://agent.robinhood.com/mcp/trading`) and places orders on your agentic
account. That slot already exists — today it's a **mock** `robinhood_execution`
provider plus a **signed, expiring, single-use trade-ticket** handoff. When you're
ready (and the MCP exposes options order tools), we swap mock → live.

It stays **paper-first by choice**, not because it's impossible: every order — paper
or live — must clear the deterministic **risk engine** first, and live execution
stays behind an explicit, audited promotion flow.

`LIVE_TRADING_ENABLED=false` and `AUTOMATIC_LIVE_TRADING_ENABLED=false` are the
defaults; missing/invalid config always resolves to live **disabled**.

---

## Quickstart

### Option A — Docker (full stack, one command)

```bash
docker compose up --build -d     # build + start the full stack
#   services: postgres + redis + api + worker + web
#   (macOS/Linux shortcut, if you have `make`:  make up)
# Web dashboard:  http://localhost:3000
# API + docs:     http://localhost:8000/docs
```

> **Windows:** `make` isn't installed by default. Easiest path — **double-click
> `start.bat`** to launch everything and open the dashboard (`stop.bat` shuts it
> down). Or run the `docker compose` commands directly (each `make <target>` is
> just a wrapper for one).

Manage / observe the stack:

```bash
docker compose ps                # service status
docker compose logs -f worker    # watch the scanner + autonomous paper trades
docker compose down              # stop everything
```

> Config lives in a single **`.env`** file (gitignored — never committed); it ships
> with safe defaults, so it runs on the simulator with no edits. **After editing
> `.env`, apply it with `docker compose up -d` (recreate)** — a plain
> `docker compose restart` reloads mounted code but **not** environment changes.

On startup the api container runs migrations, loads labelled **DEMO** data, and
serves the app — so the stack is ready as soon as the services report healthy.

### It runs in the background

Once started, the stack keeps running **detached** — no terminal needs to stay open
— and **auto-restarts after a reboot** (the services use `restart: unless-stopped`),
as long as Docker Desktop is running. The background `worker` keeps scanning and (if
enabled) paper-trading on its own.

- **See it anytime:** open <http://localhost:3000>, or double-click `start.bat`
  (which also streams live scanner / auto-trade activity).
- **Stop it:** double-click `stop.bat` (or `docker compose down`). Once stopped, it
  stays stopped until you start it again.

### Option B — Local backend (no Docker)

```bash
make venv                 # create .venv and install backend (editable)
make test-unit            # unit + safety tests (no DB needed) — should pass
# With a local Postgres + Redis running and .env configured:
make migrate && make seed
make api                  # http://localhost:8000
```

### Frontend

```bash
make web-install
cd apps/web && npm run dev   # http://localhost:3000
```

---

## What you can do

1. **Submit a ticker + thesis** (or let the model decide direction).
2. Receive a **`BUY_CALL` / `BUY_PUT` / `WATCH` / `NO_TRADE`** recommendation with
   **supporting and contradictory** evidence and catalyst component scores.
3. **Paper-trade** an approved opportunity — it passes the deterministic risk
   engine, fills under pessimistic assumptions, and records orders/fills.
4. **Close** fully or partially; the completed cycle is graded WIN/LOSS/BREAKEVEN
   with an R-multiple.
5. Track **win rate, profit factor, expectancy, drawdown, calibration** and more.
6. See the **Robinhood Readiness** panel — a single failed critical rule keeps it
   `LOCKED`.
7. Hit the **kill switch** to block new orders instantly.

…or let it run **automatically** — see [Automatic mode](#automatic-mode) below.

---

## Automatic mode

The background `worker` turns OptionPilot into a hands-off paper trader. Everything
here is **paper-only** and still passes the deterministic risk engine — the AI can
never reach a live broker.

- **News scanner.** Rotates through your `SCAN_UNIVERSE` (holdings + watchlist),
  `SCAN_MAX_TICKERS` per run every `SCAN_INTERVAL_MINUTES`, so every name gets
  news-checked within the dedup window. Catalysts come from **Alpaca News + SEC
  EDGAR**; tickers with no data/options on your data plan are skipped gracefully.
- **Autonomous paper trading.** When a news-led recommendation clears the bar —
  catalyst ≥ `AUTO_TRADE_MIN_CATALYST`, confidence ≥ `AUTO_TRADE_MIN_CONFIDENCE`
  (optionally also requiring the price model to agree, `AUTO_TRADE_REQUIRE_AGREEMENT`)
  — **and** the risk engine approves, the worker opens the paper trade itself, capped
  at `AUTO_TRADE_MAX_PER_DAY`. The defaults are a moderate **practice** bar so it
  trades regularly and learns; tighten them when moving toward live. These are
  **conviction gates, not a guarantee of profit.** Disable with `AUTO_TRADE_ENABLED=false`.
- **Learning loop.** Every actionable opportunity (traded or not) is recorded and
  its underlying outcome labelled over time, so you can see which conviction bands
  actually predict the right direction at
  `GET /api/v1/performance/opportunity-feedback`. This *informs* the bar — it never
  auto-changes it. (Foundation for an explainable model trained on real results.)

Watch it live: `docker compose logs -f worker`.

## LLM provider (including free + local)

The AI layer is **advisory only** — it classifies already-fetched news into
structured data and writes the human-readable thesis; it never decides direction or
touches execution (spec §2.3). It's swappable with one setting, and **every provider
degrades gracefully** to the deterministic stub on any error/missing key:

| `LLM_PROVIDER` | Notes |
| --- | --- |
| `deterministic` | Rule-based, no keys, no cost — the default and fallback |
| `openai` | OpenAI (`OPENAI_API_KEY`, `OPENAI_MODEL`) |
| `claude` | Anthropic (`ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`) |
| `qwen` | Qwen via any OpenAI-compatible endpoint — incl. **free local Ollama** |

**Free + local with Ollama:** install [Ollama](https://ollama.com), run
`ollama pull qwen2.5`, set `LLM_PROVIDER=qwen` (the `QWEN_*` vars already default to
Ollama at `host.docker.internal:11434`), then `docker compose up -d api worker`.
That's zero LLM cost, fully private, GPU-accelerated.

---

## Testing

```bash
make test            # full backend suite (unit + safety + integration)
make test-unit       # unit + safety only (no DB)
make lint            # ruff + import-linter (pure packages may not import I/O)
make typecheck       # mypy
make e2e             # Playwright (requires the stack to be up)
```

The integration tests run the whole app against in-memory SQLite (the ORM is
portable), so the DB-backed flow is verified with no external services. CI also
runs the real Alembic migration against Postgres.

Current status: **139 backend tests passing** (calculations, risk rules, trade
tickets, paper fills, catalyst scoring, promotion gates, the news/auto-trade
conviction gates, the learning-outcome math, and the full API flow), ruff clean.

---

## Architecture (the safety pipeline)

```
AI Trade Planner (advisory only; real LLM — OpenAI/Claude/Qwen/Ollama — or stub)
        ↓ structured proposal (never free-form text)
Deterministic Risk Engine  ← pure code; the AI cannot override it
        ↓ signed, single-use, expiring Trade Ticket (Ed25519)
Restricted Execution Service
        ↓
Paper Broker (default)   |   Robinhood Adapter (mock, live-disabled)
```

Pure, dependency-free packages enforce the boundary (CI fails if they import I/O):

- [`packages/trading-domain`](packages/trading-domain) — enums, Decimal money,
  the §5 metrics library.
- [`packages/risk-engine`](packages/risk-engine) — the deterministic risk engine.

See [docs/architecture.md](docs/architecture.md) for the full picture and a
Mermaid diagram.

## Repository layout

```
apps/web            Next.js dashboard (App Router, Tailwind, TanStack Query, Recharts)
apps/api/optionpilot FastAPI app + bounded service modules (market_data, paper_execution,
                    risk wiring, news_intelligence, signal_engine, option_selection,
                    performance, promotion, ticket, robinhood_execution, jobs, api)
packages/risk-engine   pure deterministic risk engine
packages/trading-domain pure domain vocabulary + money/metrics
infrastructure/     docker, alembic migrations, scripts
tests/              unit, integration, e2e, safety
docs/               architecture, risk, promotion, paper-broker, robinhood, security, …
```

## Implemented vs. mocked

| Area | Status |
| --- | --- |
| Money/metrics, risk engine, trade tickets, paper broker | **Implemented + tested** |
| News tiers, verification, catalyst scoring, option selection | **Implemented + tested** |
| Analysis pipeline, execution, performance, readiness, kill switch | **Implemented + tested** |
| FastAPI API + dashboard | **Implemented** |
| Market data | **Alpaca** (real quotes/Greeks/chains) when keys are set; deterministic **simulator** is the keyless default |
| Paper broker | Deterministic **simulator** with pessimistic fills — implemented + tested |
| News sourcing | **Alpaca News + SEC EDGAR** (real, live) — implemented |
| AI reasoning (classify/thesis) | **Real LLM** — OpenAI / Claude / Qwen / free local **Ollama** — with deterministic fallback |
| News scanner + autonomous paper trading | **Implemented** — paper-only, risk-gated, configurable via `.env` |
| Learning loop | **Implemented** — outcome dataset + feedback view; explainable-model training is the next step |
| ML training pipeline / registry | Explainable **baseline** + registry plumbing; full training deferred |
| Robinhood live execution | **Mock today**; live path = an MCP-client adapter to Robinhood Agentic Trading (equities live, options rolling out) — flip mock→live behind the promotion flow |

See [docs/implementation-status.md](docs/implementation-status.md) for details.

## Documentation

- [Architecture](docs/architecture.md)
- [Risk engine](docs/risk-engine.md)
- [Promotion gates](docs/promotion-gates.md)
- [Paper broker & fill simulation](docs/paper-broker.md)
- [Robinhood integration](docs/robinhood-integration.md)
- [News-source policy](docs/news-source-policy.md)
- [Security](docs/security.md)
- [Database schema](docs/database-schema.md)
- [Implementation status](docs/implementation-status.md)

## Disclaimer

OptionPilot is research/educational software. It does not provide financial advice
and makes **no claim of profitability**. Options trading involves substantial risk
of loss. You are responsible for any trades you choose to make.
