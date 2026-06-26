from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import AuditEventType, RecommendationStatus

from ...core.audit import write_audit_log
from ...core.providers import Providers
from ...db.models import TradeRecommendation, TradeSignal, User
from ...services import ExecutionService
from ..deps import get_current_user, get_providers_dep, get_session
from ..loaders import load_full_cycle
from ..schemas import PaperTradeRequest, RejectRequest
from ..serializers import cycle_to_dict, recommendation_to_dict

router = APIRouter(prefix="/api/v1/opportunities", tags=["opportunities"])


async def _load(
    session: AsyncSession, rec_id: UUID, user: User
) -> tuple[TradeRecommendation, TradeSignal]:
    rec = await session.get(TradeRecommendation, rec_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    signal = await session.get(TradeSignal, rec.signal_id)
    if signal is None or signal.user_id != user.id:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    return rec, signal


def _gate_verdict(rec: TradeRecommendation, settings) -> dict:
    """How a scanned recommendation fared against the two auto-trade gates."""
    action = rec.recommended_action
    if rec.status == "PAPER_TRADED":
        return {"label": "Auto-traded", "kind": "traded"}
    if rec.status == "REJECTED":
        reasons = rec.rejection_reasons_json or {}
        if reasons.get("failed_rules"):
            return {
                "label": "Risk-blocked",
                "kind": "risk",
                "detail": ", ".join(reasons["failed_rules"][:3]),
            }
        return {"label": "Skipped", "kind": "skipped"}
    if action == "WATCH":
        return {"label": "Watch", "kind": "watch"}
    if action in ("NO_TRADE", "REJECTED_BY_RISK_ENGINE"):
        return {"label": "No trade", "kind": "none"}
    # A tradable call/put that wasn't auto-opened => it fell short of the conviction bar.
    cat = rec.catalyst_score or 0
    conf = float(rec.confidence or 0)
    bits = []
    if cat < settings.auto_trade_min_catalyst:
        bits.append(f"catalyst {cat} < {settings.auto_trade_min_catalyst}")
    if conf < float(settings.auto_trade_min_confidence):
        bits.append(f"conf {conf:.2f} < {float(settings.auto_trade_min_confidence):.2f}")
    return {
        "label": "Below bar",
        "kind": "below",
        "detail": " · ".join(bits) or "below the auto-trade bar",
    }


@router.get("")
async def list_opportunities(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
    providers: Providers = Depends(get_providers_dep),
) -> dict:
    rows = await session.execute(
        select(TradeRecommendation, TradeSignal)
        .join(TradeSignal, TradeRecommendation.signal_id == TradeSignal.id)
        .where(TradeSignal.user_id == user.id)
        .order_by(TradeRecommendation.created_at.desc())
        .limit(1000)  # newest scans; plenty to cover every ticker's latest decision
    )
    # One row per ticker: rows are newest-first, so the first time we see a ticker
    # is its latest scan. Skipping the rest collapses repeats into a single,
    # always-current decision per ticker (the full history is kept for learning).
    items = []
    seen: set[str] = set()
    for rec, sig in rows.all():
        if sig.ticker in seen:
            continue
        seen.add(sig.ticker)
        d = recommendation_to_dict(rec, sig)
        d["verdict"] = _gate_verdict(rec, providers.settings)
        items.append(d)
    return {"items": items}


@router.get("/{rec_id}")
async def get_opportunity(
    rec_id: UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> dict:
    rec, signal = await _load(session, rec_id, user)
    return recommendation_to_dict(rec, signal)


@router.post("/{rec_id}/paper-trade")
async def paper_trade(
    rec_id: UUID,
    body: PaperTradeRequest,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
    providers: Providers = Depends(get_providers_dep),
) -> dict:
    rec, _ = await _load(session, rec_id, user)
    if rec.recommended_action not in ("BUY_CALL", "BUY_PUT"):
        raise HTTPException(
            status_code=400, detail=f"Action {rec.recommended_action} is not tradable"
        )
    if body.quantity:
        rec.suggested_quantity = body.quantity
    service = ExecutionService(session, providers)
    result = await service.open_from_recommendation(user, rec)
    cycle = await load_full_cycle(session, result.trade_cycle.id) if result.trade_cycle else None
    return {
        "approved": result.approved,
        "message": result.message,
        "decision": result.decision.to_dict(),
        "trade_cycle": cycle_to_dict(cycle, include_orders=True) if cycle else None,
    }


@router.post("/{rec_id}/reject")
async def reject_opportunity(
    rec_id: UUID,
    body: RejectRequest,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> dict:
    rec, _ = await _load(session, rec_id, user)
    rec.status = RecommendationStatus.REJECTED.value
    rec.rejection_reasons_json = {**(rec.rejection_reasons_json or {}), "user_reason": body.reason}
    await write_audit_log(
        session,
        event_type=AuditEventType.TRADE_RECOMMENDATION,
        action="REJECT_OPPORTUNITY",
        user_id=user.id,
        entity_type="recommendation",
        entity_id=str(rec.id),
        detail={"reason": body.reason},
    )
    return {"status": rec.status}
