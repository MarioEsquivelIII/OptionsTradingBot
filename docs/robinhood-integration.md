# Robinhood Integration

## Verified reality (2026-06-22)

Robinhood **Agentic Trading** launched in beta (May 2026) with an official MCP
endpoint:

```
https://agent.robinhood.com/mcp/trading
```

Key facts confirmed from Robinhood's official documentation:

- **Equities only** today. Options, crypto, event contracts and futures are listed
  as "coming soon" but are **not yet available** as of June 2026.
- The MCP is meant to be driven by an MCP **client** (Claude Desktop/Code, ChatGPT,
  Cursor) connected to a **dedicated, isolated agentic account** — not called
  directly by an arbitrary backend holding user funds.
- The agent can read account details and place trades; orders can be reviewed
  before execution.

Sources: `robinhood.com/us/en/support/articles/agentic-trading-overview/`,
`robinhood.com/us/en/agentic-trading/`,
`techcrunch.com/2026/05/27/robinhood-now-lets-your-ai-agents-trade-stocks/`.

## What this means for OptionPilot

Real options live-execution through Robinhood is **impossible today**. We do **not**
invent endpoints, scrape, browser-automate, or use unofficial libraries for
real-money execution. Instead:

1. The `LiveExecutionProvider` Protocol defines the contract
   ([`optionpilot/robinhood_execution/provider.py`](../apps/api/optionpilot/robinhood_execution/provider.py)).
2. A **`MockRobinhoodProvider`** implements it safely: `submit_order` always
   returns `submitted=false, is_mock=true`, and `verify_connection` honestly
   reports `supports_options=false`.
3. The factory `get_live_execution_provider` **hard-blocks** any attempt to obtain
   a real live provider (raises `LiveExecutionDisabledError`). `live_execution_possible`
   requires both the master switch and a verified `robinhood_provider="live"`,
   which is intentionally unwired.

## Intended workflow when options support ships

The signed trade-ticket handoff (spec §2.7, §14) is already built:

```mermaid
sequenceDiagram
    participant OP as OptionPilot
    participant Risk as Risk Engine
    participant Agent as Authorised MCP client (Claude/etc.)
    participant RH as Robinhood Agentic
    OP->>Risk: ProposedTrade
    Risk-->>OP: APPROVE
    OP->>OP: issue signed, expiring, single-use ticket (Ed25519)
    Agent->>OP: retrieve ticket
    Agent->>RH: review + submit the authorised order
    RH-->>Agent: broker status
    Agent->>OP: write status back
```

The ticket is bound to one contract / quantity / max price, expires in seconds, is
single-use (nonce), and is invalidated by quote drift, mode/limit changes, or the
kill switch. See [`optionpilot/ticket`](../apps/api/optionpilot/ticket).

**No live order is ever placed by this codebase.** The real adapter remains
unimplemented until official options support is verified.
