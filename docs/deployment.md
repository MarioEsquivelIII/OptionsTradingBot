# Deployment Guide

## Local (development)

```bash
# Configure the single .env file (gitignored; ships with safe defaults).
make up            # docker compose: postgres, redis, api, worker, web
```

`api` runs `alembic upgrade head`, seeds DEMO data, then serves on :8000. `web`
serves on :3000.

## Production checklist

1. **Secrets** (never commit): set strong `SECRET_KEY`, a persistent
   `TICKET_SIGNING_KEY_PEM` (Ed25519), and DB/Redis URLs. Use a real secrets
   backend; store only references in `broker_connections`.
2. **Safety flags** remain `LIVE_TRADING_ENABLED=false` and
   `AUTOMATIC_LIVE_TRADING_ENABLED=false` unless and until official, verified live
   options support exists *and* the promotion flow has been completed.
3. **TLS** at the edge; set `SESSION_COOKIE_SECURE=true`, restrict
   `CORS_ALLOW_ORIGINS`, and put the API behind a reverse proxy.
4. **Database**: managed Postgres with backups; run `alembic upgrade head` on
   deploy. The `audit_logs` trigger is created by migration `0001`.
5. **Workers**: run `python -m optionpilot.jobs.worker` (or scale out with Dramatiq
   + Redis and distributed locks).
6. **Observability**: set `LOG_JSON=true`; ship structured logs. Never log secrets.
7. **Quality gates**: run `make check` (lint, import boundaries, mypy, unit +
   safety + integration tests) and `cd apps/web && npm run build`. No CI workflow
   ships with the repo; wire these into your own pipeline.

## Images

- `infrastructure/docker/api.Dockerfile` — API + worker (one image).
- `infrastructure/docker/web.Dockerfile` — Next.js.

Build for production with `next build && next start` (the Dockerfile uses dev for
the local research tool; switch to build/start for production).
