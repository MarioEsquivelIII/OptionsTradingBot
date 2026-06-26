# Implementation Status

Honest accounting of what is implemented, what is mocked, and what is deferred.
This build is a **vertical slice**: deep on the safety core and paper-trading,
thin-but-working on news/AI/ML and the dashboard.

## Implemented and tested

- **Money & metrics** (`trading_domain`): net P&L, initial risk, R-multiple,
  win/loss/breakeven classification, win rate (breakeven excluded), profit factor,
  $ and R expectancy, drawdown, streaks. Decimal throughout.
- **Deterministic risk engine** (`risk_engine`): all §13 rules, sizing, kill
  switch, ticket checks. Pure function; AI cannot override.
- **Trade tickets**: Ed25519 sign/verify, expiry, single-use, drift, tamper.
- **Paper broker**: pessimistic fills, partial fills, no-fill, stale-quote/market
  rejects, idempotency, positions/equity, expiration, reconciliation.
- **Market-data simulator**: deterministic chains priced with Black–Scholes Greeks.
- **News intelligence**: source tiers, verification rule, event fingerprint dedup,
  catalyst scoring (0–100, configurable thresholds).
- **Signal + option selection**: explainable baseline model; chain filtering,
  liquidity/DTE/delta/expected-move filters, ranking, stored rejection reasons.
- **Services + API**: analysis pipeline, execution, performance, readiness/promotion,
  kill switch; full FastAPI surface (§21) with generated OpenAPI.
- **DB**: 21 tables, Alembic migration, append-only audit log (trigger + ORM guard).
- **Alpaca real-data adapter** (`market_data/alpaca.py`): `MarketDataProvider` over
  Alpaca's snapshot/chain/contracts/bars endpoints (real bid/ask, Greeks, IV, open
  interest). Flag-gated via `MARKET_DATA_PROVIDER=alpaca` + `ALPACA_*` keys; pure
  parsers unit-tested; never hits the network in tests.
- **LLM provider layer** (`ai/llm.py`): swappable `deterministic | claude | openai`.
  Claude via the official `anthropic` SDK (default `claude-opus-4-8`), OpenAI via the
  `openai` SDK. Both fall back to the deterministic stub on any error/missing key.
  Advisory only (§2.3) — never touches execution.
- **Tests**: 112 backend tests (unit + safety + integration) passing; ruff clean.

## Mocked / simplified (clearly labelled)

- **Robinhood live options execution** — **mock only**. Options agentic trading is
  unavailable as of 2026-06; the live factory hard-blocks. See
  [robinhood-integration.md](robinhood-integration.md).
- **AI reasoning** — defaults to the deterministic, rule-based stub (no external
  calls, no cost). Real reasoning via Claude or OpenAI is now implemented and
  one config flip away (`LLM_PROVIDER` + key). Direction is decided by the
  statistical model regardless; the LLM only writes prose and can never reach
  execution (§2.3).
- **Market data** — deterministic **simulator** is the default; the **Alpaca** real
  data adapter is implemented and feature-flagged (`MARKET_DATA_PROVIDER=alpaca`),
  never used in tests.
- **Paper broker** — orders execute through the deterministic `SimulatedPaperBroker`
  (pessimistic fills). With `MARKET_DATA_PROVIDER=alpaca` it is fed *real* Alpaca
  quotes/Greeks. An Alpaca paper-*broker* adapter (routing orders to an Alpaca paper
  account) is the next follow-up; the simulator + real data is the safe default.
- **Paper broker durability** — the simulator keeps an in-process ledger; the DB is
  the source of truth for trade cycles. Reconstructing broker state from the DB on
  restart is a documented follow-up.

## Deferred (interfaces/plumbing present)

- **ML pipeline**: full feature store, chronological training, MLflow registry,
  champion/challenger automation, calibration-driven sizing. The `model_versions`
  table, a seeded CHAMPION, an explainable baseline, and calibration *display*
  exist; calibration is **not** used for sizing (per §16.4).
- **Background jobs**: APScheduler worker with expiration/snapshot/reconcile jobs is
  present; Dramatiq + Redis with distributed locks is the scale-out target.
- **Shadow / live-approval / automatic** modes: gates are encoded and gated behind
  the disabled live path; the runtime live paths are intentionally unreachable.

## Acceptance criteria (§27) — status

✓ add ticker + thesis · ✓ analyze · ✓ BUY_CALL/BUY_PUT/WATCH/NO_TRADE · ✓ evidence
+ contradictory evidence · ✓ liquid contract selection · ✓ deterministic risk
approve/reject · ✓ place paper trade · ✓ orders + fills stored · ✓ partial exits ·
✓ WIN/LOSS/BREAKEVEN classification · ✓ accurate P&L/win-rate/profit-factor/
expectancy/drawdown · ✓ dashboard · ✓ readiness visible · ✓ failed rule keeps
Robinhood LOCKED · ✓ kill switch works · ✓ no real trade under default config ·
✓ automated tests for critical calculations + safety controls · ✓ Robinhood clearly
mocked/labelled.
