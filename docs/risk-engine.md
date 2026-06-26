# Risk Engine

The risk engine ([`packages/risk-engine`](../packages/risk-engine)) is **normal,
deterministic application code** — pure, with no I/O, no globals, and no AI. It is
the single authority on whether an order may execute. `evaluate(context)` returns:

```json
{
  "approved": false,
  "decision": "REJECT",
  "rules_checked": ["GLOBAL_KILL_SWITCH", "STALE_QUOTE", ...],
  "failed_rules": ["STALE_QUOTE"],
  "warnings": [],
  "maximum_allowed_quantity": 0,
  "approved_limit_price": null
}
```

## Why it cannot be overridden by the AI

`evaluate` is a pure function of a `RiskContext` dataclass. The application layer
builds that context from validated data; the LLM never supplies it. The test
`test_engine_is_pure_function` pins this property, and `test_closing_order_*` /
the safety suite prove each rule independently blocks.

## Rules (spec §13)

Checked every evaluation (opening-only rules are skipped for closing orders):

| Group | Rules |
| --- | --- |
| Authorisation | global kill switch, live-mode authorised, automatic-mode enabled |
| Strategy/model | supported strategy (LONG_CALL/LONG_PUT only), strategy approved, model approved, ticker approved, contract supported |
| Quote quality | quote freshness, bid/ask spread, open interest, volume |
| Contract | DTE range, **0DTE forbidden**, delta range |
| Sizing | per-trade risk (max contracts that fit; **never rounded up**) |
| Loss limits | daily loss, weekly loss, max drawdown |
| Exposure | open-position limit, per-ticker limit, max trades/day, correlated exposure |
| Idempotency | duplicate order key |
| Availability | broker available, data provider available |
| Tickets (live) | signature valid, not expired, price within drift tolerance, manual approval present |

## Default limits

| Limit | Paper | Initial live |
| --- | --- | --- |
| Max risk / trade | 2% | 2% (1 contract) |
| Max daily loss | 2% | 2% |
| Max weekly loss | 4% | 4% |
| Max drawdown | 10% | 7.5% |
| Max simultaneous positions | 5 | 3 |
| Max positions / ticker | 1 | 1 |

If a single contract exceeds the permitted per-trade risk, the trade is
**rejected** — risk is never rounded up to force a trade.

## Severity → blocking

Each rule yields a `RuleResult` with a severity. Failing rules of severity
`MEDIUM`/`HIGH`/`CRITICAL` block approval; `LOW`/`INFO` become warnings. The
decision lists every rule checked, so the outcome is fully auditable.

## Kill switch

A global kill switch (DB-backed singleton + audit/risk events) blocks all new live
orders. A "full shutdown" also blocks paper orders. It preserves open positions for
manual review, requires **explicit** reactivation, and never reactivates itself.
