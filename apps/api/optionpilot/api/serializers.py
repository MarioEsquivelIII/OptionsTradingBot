"""ORM -> JSON-friendly dict serializers for API responses."""

from __future__ import annotations

from typing import Any

from ..db.models import (
    AuditLog,
    Order,
    RiskEvent,
    TradeCycle,
    TradeRecommendation,
    TradeSignal,
)


def _s(value: Any) -> Any:
    if value is None:
        return None
    return str(value)


def signal_to_dict(s: TradeSignal) -> dict:
    return {
        "id": str(s.id),
        "ticker": s.ticker,
        "direction": s.direction,
        "confidence": _s(s.confidence),
        "expected_move_percentage": _s(s.expected_move_percentage),
        "expected_time_horizon_days": s.expected_time_horizon_days,
        "market_regime": s.market_regime,
        "underlying_price": _s(s.underlying_price),
        "thesis": s.thesis_json,
        "contradictory_evidence": s.contradictory_evidence_json,
        "generated_at": _s(s.generated_at),
    }


def recommendation_to_dict(r: TradeRecommendation, signal: TradeSignal | None = None) -> dict:
    return {
        "id": str(r.id),
        "signal_id": str(r.signal_id),
        "recommended_action": r.recommended_action,
        "option_type": r.option_type,
        "contract_symbol": r.contract_symbol,
        "suggested_strike": _s(r.suggested_strike),
        "suggested_expiration": _s(r.suggested_expiration),
        "suggested_quantity": r.suggested_quantity,
        "maximum_entry_price": _s(r.maximum_entry_price),
        "estimated_maximum_loss": _s(r.estimated_maximum_loss),
        "confidence": _s(r.confidence),
        "scores": {
            "catalyst": r.catalyst_score,
            "evidence": r.evidence_score,
            "materiality": r.materiality_score,
            "directional_clarity": r.directional_clarity_score,
            "freshness": r.freshness_score,
            "options_quality": r.options_quality_score,
            "model_agreement": r.model_agreement_score,
        },
        "status": r.status,
        "rejection_reasons": r.rejection_reasons_json,
        "created_at": _s(r.created_at),
        "signal": signal_to_dict(signal) if signal else None,
    }


def order_to_dict(o: Order) -> dict:
    return {
        "id": str(o.id),
        "broker": o.broker,
        "broker_order_reference": o.broker_order_reference,
        "side": o.side,
        "position_effect": o.position_effect,
        "order_type": o.order_type,
        "requested_limit_price": _s(o.requested_limit_price),
        "quantity": o.quantity,
        "status": o.status,
        "rejection_reason": o.rejection_reason,
        "submitted_at": _s(o.submitted_at),
        "filled_at": _s(o.filled_at),
        "fills": [
            {
                "quantity": f.quantity,
                "fill_price": _s(f.fill_price),
                "bid_at_fill": _s(f.bid_at_fill),
                "ask_at_fill": _s(f.ask_at_fill),
                "midpoint_at_fill": _s(f.midpoint_at_fill),
                "fees": _s(f.fees),
                "slippage": _s(f.slippage),
                "filled_at": _s(f.filled_at),
            }
            for f in o.fills
        ],
    }


def cycle_to_dict(c: TradeCycle, include_orders: bool = False) -> dict:
    data = {
        "id": str(c.id),
        "mode": c.mode,
        "broker": c.broker,
        "underlying_symbol": c.underlying_symbol,
        "option_symbol": c.option_symbol,
        "option_type": c.option_type,
        "strike_price": _s(c.strike_price),
        "expiration_date": _s(c.expiration_date),
        "dte_at_entry": c.dte_at_entry,
        "initial_quantity": c.initial_quantity,
        "current_open_quantity": c.current_open_quantity,
        "total_entry_cost": _s(c.total_entry_cost),
        "total_exit_value": _s(c.total_exit_value),
        "fees": _s(c.fees),
        "estimated_slippage": _s(c.estimated_slippage),
        "realized_pnl": _s(c.realized_pnl),
        "return_percentage": _s(c.return_percentage),
        "initial_risk": _s(c.initial_risk),
        "r_multiple": _s(c.r_multiple),
        "outcome": c.outcome,
        "exit_reason": c.exit_reason,
        "status": c.status,
        "entry_started_at": _s(c.entry_started_at),
        "fully_closed_at": _s(c.fully_closed_at),
    }
    if include_orders:
        data["orders"] = [order_to_dict(o) for o in c.orders]
    return data


def risk_event_to_dict(e: RiskEvent) -> dict:
    return {
        "id": str(e.id),
        "severity": e.severity,
        "rule_name": e.rule_name,
        "description": e.description,
        "action_taken": e.action_taken,
        "context": e.context_json,
        "created_at": _s(e.created_at),
        "resolved_at": _s(e.resolved_at),
    }


def audit_to_dict(a: AuditLog) -> dict:
    return {
        "id": str(a.id),
        "created_at": _s(a.created_at),
        "event_type": a.event_type,
        "action": a.action,
        "entity_type": a.entity_type,
        "entity_id": a.entity_id,
        "severity": a.severity,
        "detail": a.detail_json,
        "entry_hash": a.entry_hash,
        "previous_hash": a.previous_hash,
    }
