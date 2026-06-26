# Promotion Gates & Readiness

Promotion toward live trading is **never automatic**. Passing the thresholds only
makes a user *eligible to request* promotion; activation requires an explicit,
audited, multi-step confirmation (spec §2.2). A single failed **critical** rule
keeps the next mode `LOCKED`.

## Paper → Shadow eligibility (§15.1)

Evaluated by the pure `evaluate_paper_to_shadow`
([`optionpilot/promotion/evaluator.py`](../apps/api/optionpilot/promotion/evaluator.py)).
Critical rules (all must pass), with configurable defaults:

- ≥ 200 completed paper trades
- ≥ ~6 months (182 days) of forward paper trading
- ≥ 30 trades per enabled strategy
- Positive net P&L after conservative slippage and fees
- Profit factor ≥ 1.35
- Average expectancy ≥ +0.10R per trade
- Maximum drawdown ≤ 10%
- Positive in ≥ 4 of the most recent 5 months
- No single trade / single ticker dominates total profit
- No expiration-management failures, duplicate-order incidents,
  unauthorized-strategy incidents, stale-quote executions, or risk-limit bypasses
- ≥ 60 recent days without a critical operational incident
- **Statistical:** lower bound of the 95% bootstrap CI for R expectancy > 0

"Results across multiple market regimes" is tracked as an advisory (non-blocking)
warning in this slice.

## Statistical reliability (§15.2)

[`optionpilot/promotion/statistics.py`](../apps/api/optionpilot/promotion/statistics.py)
provides (all seeded for reproducibility):

- **Bootstrap CI** for mean R expectancy and win rate (percentile method).
- **Sensitivity**: expectancy after removing the single best trade; expectancy
  under worse slippage.
- **Monte Carlo**: shuffle trade order to estimate the drawdown distribution and a
  **risk-of-ruin** probability.

We never claim statistical certainty — these are decision aids.

## Later modes (encoded, gated off)

- **Shadow** (≥ 30 trading days): generate the exact live trade that *would* be
  proposed, capture contemporaneous quotes, compare expected paper vs. live fills —
  but never submit.
- **Live approval**: every order requires explicit user approval, showing the full
  ticket, max loss, reasons, supporting + contradictory evidence, current quote,
  spread, DTE, account risk, and suspension triggers.
- **Live approval → limited automatic** (§15.5): ≥ 50 approved live trades, ≥ 60
  days live, positive live P&L, live profit factor ≥ 1.20, live R expectancy > 0,
  live drawdown ≤ 7.5%, no critical incidents, live not > 30% worse than paper, and
  the paper strategy still passing.

## Rolling revocation (§15.6)

Eligibility is not permanent. New live trades are suspended automatically when any
critical rule fails (drawdown/loss limits breached, model retired, strategy
disabled, reconciliation mismatch, repeated errors, stale data, kill switch, or
significant rolling degradation). The app always explains *why* trading was
suspended.

## Readiness panel

`GET /api/v1/readiness` returns each rule with pass/fail + detail, the overall
`LOCKED`/`ELIGIBLE` status, and the bootstrap CI. The dashboard renders it with a
✓/✗ per rule — exactly the §16.7 panel.
