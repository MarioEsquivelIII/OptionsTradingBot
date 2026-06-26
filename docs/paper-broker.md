# Paper Broker & Fill Simulation

The paper broker ([`optionpilot/paper_execution`](../apps/api/optionpilot/paper_execution))
implements the `PaperBroker` interface: submit/cancel/status/fills/positions/equity,
close, simulate expiration, and reconcile. Two implementations:

- **Deterministic simulator** (default) — an in-process ledger used in all tests
  and keyless development.
- **Alpaca paper adapter** (feature-flagged) — real option chains, Greeks, IV, OI
  and limit orders when `ALPACA_*` keys are set. Never used in tests.

## Pessimistic fills

Fill pricing is intentionally conservative — you never get the midpoint for free.
The pure function `simulate_fill` (independently tested) computes:

```
half_spread = (ask - bid) / 2
BUY  fill = midpoint + aggressiveness × half_spread   (+ extra slippage), capped at ask
SELL fill = midpoint − aggressiveness × half_spread   (− extra slippage), floored at bid
```

Default `aggressiveness = 0.75`. **Worked example** (the unit test pins these):

```
Bid 2.00, Ask 2.40 → midpoint 2.20, half-spread 0.20
BUY  fill = 2.20 + 0.75 × 0.20 = 2.35
SELL fill = 2.20 − 0.75 × 0.20 = 2.05
```

A fill occurs only when reachable under the limit (BUY: `fill ≤ limit`; SELL:
`fill ≥ limit`). Otherwise the order rests **unfilled** (no impossible fills). A
reported fill price is **always** within `[bid, ask]`.

Also modelled: configurable extra slippage (bps), **partial fills** (capped by
available liquidity), order rejection, **quote staleness**, and market-session
restrictions. Idempotent submits return the original order.

## P&L and outcomes

For a long call/put:

```
initial capital at risk = premium paid + entry fees      (= max loss)
net realized P&L = exit proceeds − entry cost − fees − slippage
R-multiple = net realized P&L ÷ initial capital at risk
```

On full close the cycle is graded with a configurable breakeven band
(`±0.10%` of initial risk by default): above → WIN, below → LOSS, within →
BREAKEVEN. A correct direction prediction can still be a LOSS (e.g. IV crush) —
the completed options trade is what counts.

## Expiration

`simulate_expiration(as_of)` settles long options at intrinsic value vs. the
underlying (ITM credits intrinsic, OTM expires worthless) and records a synthetic
closing order for the audit trail. A scheduled job flags positions near expiry so
none lapse unintentionally.
