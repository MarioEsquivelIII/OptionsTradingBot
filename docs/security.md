# Security

## Authentication

- Single-user local-first: one seeded user, **Argon2** password hashing (passlib),
  JWT session tokens. The schema stays multi-user ready; per-user scoping is applied
  in queries. In non-production, requests without a token resolve to the default
  user so the local dashboard is usable; production requires a valid token.
- Admin-only operations (model promote/retire) require `is_admin`.

## Secrets

- **Never stored in plaintext columns.** `broker_connections` holds only an
  `encrypted_credentials_reference` pointing into a secrets backend.
- The Ed25519 ticket signing key comes from `TICKET_SIGNING_KEY_PEM` (ephemeral in
  dev). `SECRET_KEY` signs JWTs.
- Logging **redacts** any key containing password/secret/token/credential/signature/
  api_key (see `core/audit.py` and structlog config). Secrets, session tokens, and
  broker credentials are never logged.

## Trade tickets (replay/tamper protection)

Ed25519-signed, short-TTL, single-use (nonce store), bound to one contract /
quantity / max price. Verification independently checks signature (tamper),
expiry, single-use, and quote drift. Tests cover unsigned/expired/reused/modified/
drifted tickets.

## Application hardening

- **CORS** restricted to an allowlist (`CORS_ALLOW_ORIGINS`).
- **Rate limiting** (in-memory token bucket per client IP) + security headers
  (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).
- **Input validation** via Pydantic (API) and Zod (frontend). **SQL injection**
  avoided by using the SQLAlchemy ORM (no string-built SQL).
- **Idempotency keys** on orders; the paper broker also dedupes by key.
- **Append-only audit log**: enforced by a Postgres trigger *and* an ORM
  `before_flush` guard (works on any backend). Hash-chained for tamper-evidence.
- TLS is assumed at the deployment edge; set `SESSION_COOKIE_SECURE=true` in
  production.

## Least privilege & live-execution gating

- The mock Robinhood adapter cannot place real orders. The live factory hard-blocks
  unless `live_execution_possible` (master switch + verified live provider), which
  is intentionally unreachable in this build.
- `LIVE_TRADING_ENABLED` / `AUTOMATIC_LIVE_TRADING_ENABLED` default to `false`;
  missing/invalid config resolves to live **disabled**.

## Quality gates

Run `make check` to execute the full gate locally: ruff, import-linter (boundary
enforcement), mypy, the unit + safety suite, and the integration suite. The
frontend is verified with `cd apps/web && npm run build`, and `pip-audit` can be
run as an advisory dependency scan. No CI workflow is bundled with the repo — wire
these commands into your own pipeline when you create the repository.

## Never logged

API secrets · session tokens · full credentials · Robinhood credentials ·
encryption keys · ticket signatures.
