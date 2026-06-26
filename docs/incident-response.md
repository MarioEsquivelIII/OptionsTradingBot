# Incident Response

## Immediate: hit the kill switch

1. **Risk Center → Activate (full shutdown)** in the dashboard, or
   `POST /api/v1/risk/kill-switch {"reason": "...", "full_shutdown": true}`.
2. This blocks all new orders (paper and live), preserves open positions for manual
   review, and writes a CRITICAL risk event + audit entry. It **never** reactivates
   itself — reactivation is explicit.

## Triage

- **Audit Log** (`/audit`) — immutable, hash-chained history of every auth, settings
  change, risk decision, order, kill-switch action, and model promotion.
- **Risk Center** (`/risk`) — recent risk events with severity and rule.
- **Reconciliation** — `reconcile_positions` compares DB cycles vs. broker
  positions; mismatches are logged.

## Common scenarios

| Symptom | Likely cause | Action |
| --- | --- | --- |
| Orders rejected `STALE_QUOTE` | data provider lag | check provider health; quotes older than `QUOTE_STALENESS_SECONDS` are refused by design |
| Orders rejected `WIDE_BID_ASK_SPREAD` | illiquid contract | expected protection; widen `MAX_BID_ASK_SPREAD_PCT` only deliberately |
| Readiness flipped to LOCKED | a critical rule failed | open `/readiness`; the failing rule is named with detail |
| Audit write error `AuditLogImmutableError` | code attempted to mutate audit | a bug — audit is append-only by design; investigate the caller |
| Reconciliation mismatch | broker/DB drift | suspend new trades, reconcile, then resume |

## Recovery

1. Resolve the root cause.
2. Verify with `make test` and a manual paper trade.
3. Deactivate the kill switch (explicit) once confident.
4. Record findings; if a promotion rule was implicated, re-run readiness.

## Escalation triggers (automatic suspension, §15.6)

Max drawdown exceeded · daily/weekly loss limit reached · model retired · strategy
disabled · reconciliation mismatch · repeated order errors · stale market data ·
critical risk incident · kill switch enabled · promotion requirements no longer met.
The app always explains exactly why trading was suspended.
