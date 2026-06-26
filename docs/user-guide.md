# User Guide

OptionPilot is a **paper-first** options research tool. It never claims a strategy
is profitable, and it will not place real-money trades.

## 1. Submit an idea

**My Stock Ideas** → enter a ticker, optionally your bullish/bearish view and a
thesis, then **Analyse**. The system fetches market data, runs the baseline model,
selects a contract, scores the catalyst, and produces a recommendation.

## 2. Read the recommendation

You'll see one of **BUY_CALL / BUY_PUT / WATCH / NO_TRADE** with:

- the model's plain-language thesis,
- **supporting** and **contradictory** evidence,
- the suggested contract, strike, expiration, and **max loss per contract**,
- catalyst component scores (evidence, materiality, direction, freshness, options
  quality, model agreement).

`WATCH`/`NO_TRADE` are legitimate outcomes — avoiding a bad trade is a good
decision, not a loss.

## 3. Paper trade

On the **Opportunity Feed** (or directly under a fresh recommendation), click
**Paper trade**. The deterministic risk engine checks everything (quote freshness,
spread, liquidity, DTE, sizing, limits, kill switch). If approved, the order fills
under conservative assumptions and a position opens. If rejected, you'll see exactly
which rule blocked it.

## 4. Manage positions

**Open Positions** → close fully or partially. Exits use limit logic with
conservative slippage; you'll never see an impossible fill. On full close, the trade
is graded **WIN / LOSS / BREAKEVEN** with an R-multiple.

## 5. Track performance

**Performance** and **Overview** show net P&L, win rate, profit factor, expectancy,
drawdown, calibration buckets, and breakdowns. **Confidence is not used for
position sizing** until calibration is demonstrated.

## 6. Check readiness

**Robinhood Readiness** lists every promotion rule with ✓/✗. A single failed
critical rule keeps the status **LOCKED**. Promotion toward live trading is never
automatic and, in this build, live execution is disabled entirely.

## 7. Safety controls

- The **mode banner** is always visible (PAPER by default) and flags whether live
  execution is possible (it isn't, by default).
- **Risk Center** has the emergency **kill switch** — it blocks new orders instantly
  and requires explicit reactivation.
- The **Audit Log** records everything immutably.
