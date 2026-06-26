# Architecture

OptionPilot separates **AI reasoning**, **deterministic risk checks**, **broker
execution**, **data ingestion**, **performance evaluation**, and **presentation**
into clear boundaries. The most important boundary is that the AI can never reach
the broker except through the deterministic risk engine and a signed trade ticket.

## The safety pipeline

```mermaid
flowchart TD
    A[AI Trade Planner<br/>advisory only] -->|structured proposal| B[Deterministic Risk Engine<br/>pure code]
    B -->|approved| C[Signed single-use Trade Ticket<br/>Ed25519, expiring]
    B -->|rejected| R[Risk event + audit log]
    C --> D[Restricted Execution Service]
    D --> E[Paper Broker<br/>default]
    D -. live disabled .-> F[Robinhood Adapter<br/>mock]
    E --> G[(Orders / Fills / Trade Cycles)]
    G --> H[Performance Evaluator]
    H --> I[Promotion Gates / Readiness]
    I -->|explicit multi-step confirm| J[Mode promotion]
```

The AI/LLM only produces **summaries, theses, and rejection explanations** from
already-structured, already-verified inputs. Direction is decided by a
deterministic statistical model, never by the LLM (spec §11). The risk engine is a
**pure function** of a `RiskContext`; there is no code path by which an AI response
changes its verdict.

## Package boundaries (enforced by import-linter)

```mermaid
flowchart LR
    subgraph pure[pure - no I/O imports allowed]
      TD[trading_domain<br/>enums, money, metrics]
      RE[risk_engine<br/>deterministic rules]
    end
    subgraph app[optionpilot - I/O, services, API]
      MD[market_data] --> SVC[services]
      PB[paper_execution] --> SVC
      NI[news_intelligence] --> SVC
      SE[signal_engine] --> SVC
      OS[option_selection] --> SVC
      TK[ticket] --> SVC
      RH[robinhood_execution<br/>mock] --> SVC
      SVC --> API[FastAPI routers]
    end
    SVC --> RE
    SVC --> TD
    API --> WEB[Next.js dashboard]
```

`import-linter` (configured in `pyproject.toml`) fails the build if
`trading_domain` or `risk_engine` import any I/O library (sqlalchemy, httpx, redis,
fastapi, …). This keeps the safety-critical logic deterministic and trivially
testable.

## Request flow: submit a ticker → paper trade

1. **`POST /api/v1/user-ideas`** — persist the idea, then run `AnalysisService`:
   market data → features → baseline signal → blend with the user's thesis →
   option selection → catalyst component scores → persisted signal + recommendation
   (with supporting/contradictory evidence).
2. **`POST /api/v1/opportunities/{id}/paper-trade`** — `ExecutionService` fetches a
   fresh quote, builds a `ProposedTrade`, runs the **risk engine**, and only on
   approval submits to the paper broker. Orders/fills/trade-cycle persist; every
   decision is audited.
3. **`POST /api/v1/trades/{id}/close`** — symmetric; on full close the cycle is
   graded WIN/LOSS/BREAKEVEN with an R-multiple.
4. **Performance / Readiness** recompute from stored cycles.

## Technology

- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic,
  PostgreSQL, Redis. Background jobs via APScheduler (Dramatiq + Redis is the
  scale-out target).
- **Frontend:** Next.js (App Router), TypeScript, Tailwind, TanStack Query,
  Recharts, Zod.
- **Quant/ML:** NumPy/pandas/SciPy/scikit-learn; an explainable baseline model in
  this slice.

## Money & time conventions

- All currency is `Decimal`; Postgres `NUMERIC`. **No floats** for stored money.
- All timestamps are timezone-aware **UTC** internally; user timezone is for
  presentation only.
- UUID primary keys; `created_at`/`updated_at` on relevant tables; append-only
  `audit_logs`.
