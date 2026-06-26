# Database Schema

PostgreSQL via SQLAlchemy 2 + Alembic. Models live in
[`optionpilot/db/models.py`](../apps/api/optionpilot/db/models.py). Types are
**portable** (native `uuid`/`jsonb` on Postgres; `CHAR(32)`/`json` on SQLite for
fast tests) via `db/base.py`. Money is `NUMERIC` (never float); timestamps are
timezone-aware UTC.

## Tables (21)

| Table | Purpose |
| --- | --- |
| `users` | the local user; mode + live flags + risk profile |
| `risk_profiles` | configurable §13 limits backing `users.risk_profile_id` |
| `broker_connections` | broker links; only a **reference** to credentials, never the secret |
| `watchlists`, `watchlist_items` | user watchlists |
| `user_ideas` | submitted ticker + thesis + requested direction |
| `strategies` | LONG_CALL / LONG_PUT (v1), with filters + enable flags |
| `model_versions` | model registry (TRAINING/CHALLENGER/CHAMPION/REJECTED/RETIRED) |
| `news_events` | deduplicated events with 3 distinct timestamps + fingerprint |
| `news_sources` | per-source tier, primary flag, supports/contradicts |
| `event_company_impacts` | affected companies, relationship, materiality, scores |
| `trade_signals` | direction, confidence, expected move, thesis, contradictory evidence |
| `trade_recommendations` | action + contract + catalyst component scores + status |
| `trade_cycles` | one complete position lifecycle = one trade |
| `orders` | per-order; idempotency key, limit price, status |
| `fills` | per-fill; bid/ask/mid/quote-ts, fees, slippage |
| `daily_account_snapshots` | equity/drawdown per user/mode/date |
| `promotion_evaluations` | stored readiness evaluations |
| `risk_events` | rule, severity, action taken, context |
| `audit_logs` | **append-only**, hash-chained |
| `kill_switch_state` | singleton global kill switch |

## Conventions

- UUID primary keys; `created_at`/`updated_at` on most tables.
- Enums stored as their string values (`String`), validated in the Pydantic/domain
  layer.
- Every `trade_signal` references the exact `model_version` responsible for it.
- `audit_logs` UPDATE/DELETE are blocked by a DB trigger (migration `0001`) **and**
  an ORM `before_flush` guard.

## Migrations

```bash
make migrate                 # alembic upgrade head
make revision m="message"    # autogenerate a new migration
```

The initial migration builds all tables from the ORM metadata and installs the
audit-immutability trigger. CI runs it against a real Postgres service.
