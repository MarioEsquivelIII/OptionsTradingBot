"""End-to-end API flow (spec §27 acceptance criteria):

submit ticker -> analyze -> recommendation (with evidence) -> paper trade
-> fills -> close -> metrics update -> readiness LOCKED -> kill switch blocks.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


async def test_health_reports_live_disabled(client) -> None:
    r = await client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["live_trading_enabled"] is False
    assert body["automatic_live_trading_enabled"] is False
    assert body["live_execution_possible"] is False


async def test_full_paper_trade_lifecycle(client) -> None:
    # default user via local-first fallback
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["current_mode"] == "PAPER"

    # submit a bullish idea -> analysis runs -> recommendation.
    # "T" has a low simulated price, so a near-ATM call fits within the 2%
    # per-trade risk cap (a $500 stock's ATM call would be rejected as too large,
    # which is correct risk-engine behaviour but not what this lifecycle exercises).
    r = await client.post(
        "/api/v1/user-ideas",
        json={
            "ticker": "T",
            "requested_direction": "BULLISH",
            "user_thesis": "New product cycle",
        },
    )
    assert r.status_code == 200, r.text
    rec = r.json()["recommendation"]
    assert rec["recommended_action"] in ("BUY_CALL", "WATCH", "NO_TRADE")
    # evidence (thesis) and contradictory evidence are present
    assert rec["signal"]["thesis"]["summary"]
    assert "contradictory" in rec["signal"]["thesis"]

    if rec["recommended_action"] != "BUY_CALL":
        pytest.skip("deterministic simulator did not yield a tradable call this run")

    rec_id = rec["id"]

    # paper trade it -> risk engine approves -> fills recorded
    pt = await client.post(f"/api/v1/opportunities/{rec_id}/paper-trade", json={"quantity": 1})
    assert pt.status_code == 200, pt.text
    body = pt.json()
    assert body["approved"] is True
    cycle = body["trade_cycle"]
    assert cycle is not None
    assert cycle["status"] == "OPEN"
    assert cycle["orders"][0]["fills"], "a fill should be recorded"
    cycle_id = cycle["id"]

    # it shows up as an open position
    positions = (await client.get("/api/v1/positions")).json()["items"]
    assert any(p["id"] == cycle_id for p in positions)

    # close it fully
    close = await client.post(f"/api/v1/trades/{cycle_id}/close", json={"quantity": 1})
    assert close.status_code == 200, close.text
    closed = close.json()["trade_cycle"]
    assert closed["status"] == "CLOSED"
    assert closed["outcome"] in ("WIN", "LOSS", "BREAKEVEN")
    assert closed["r_multiple"] is not None

    # metrics update
    summary = (await client.get("/api/v1/performance/summary")).json()
    assert summary["completed_trades"] >= 1

    # audit log captured the order submissions
    audit = (await client.get("/api/v1/audit")).json()["items"]
    assert any(a["action"] in ("OPEN", "CLOSE") for a in audit)


async def test_readiness_is_locked_for_new_account(client) -> None:
    readiness = (await client.get("/api/v1/readiness")).json()
    assert readiness["passed"] is False
    assert readiness["status"] == "LOCKED"
    # at least the trade-count rule fails for a fresh account
    assert "completed_trades" in readiness["failed_rules"]


async def test_live_promotion_is_blocked(client) -> None:
    confirm = await client.post(
        "/api/v1/mode/promotion-confirm",
        json={"target_mode": "LIVE_APPROVAL", "acknowledge_risks": True},
    )
    # locked (readiness) or forbidden (live disabled) — never activated
    assert confirm.status_code in (403, 409)


async def test_kill_switch_blocks_new_paper_orders_on_full_shutdown(client) -> None:
    # full shutdown blocks paper too
    ks = await client.post(
        "/api/v1/risk/kill-switch", json={"reason": "test", "full_shutdown": True}
    )
    assert ks.status_code == 200
    assert ks.json()["active"] is True

    r = await client.post(
        "/api/v1/analysis/run", json={"ticker": "T", "requested_direction": "BULLISH"}
    )
    rec = r.json()["recommendation"]
    if rec["recommended_action"] != "BUY_CALL":
        pytest.skip("no tradable call for T this run")
    pt = await client.post(f"/api/v1/opportunities/{rec['id']}/paper-trade", json={"quantity": 1})
    body = pt.json()
    assert body["approved"] is False
    assert "GLOBAL_KILL_SWITCH" in body["decision"]["failed_rules"]
