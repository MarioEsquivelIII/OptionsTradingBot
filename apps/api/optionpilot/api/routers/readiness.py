from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import AuditEventType, Severity, TradingMode

from ...config import get_settings
from ...core.audit import write_audit_log
from ...db.models import User
from ...services import evaluate_and_store, evaluation_to_dict
from ..deps import get_current_user, get_session
from ..schemas import PromotionRequest

router = APIRouter(prefix="/api/v1", tags=["readiness"])


@router.get("/readiness")
async def readiness(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    evaluation = await evaluate_and_store(session, user, persist=False)
    payload = evaluation_to_dict(evaluation)
    payload["robinhood_status"] = (
        "LOCKED" if not evaluation.passed else "ELIGIBLE_PENDING_CONFIRMATION"
    )
    return payload


@router.post("/readiness/evaluate")
async def evaluate(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    evaluation = await evaluate_and_store(session, user, persist=True)
    return evaluation_to_dict(evaluation)


@router.post("/mode/promotion-request")
async def promotion_request(
    body: PromotionRequest,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> dict:
    """Step 1 of promotion: check eligibility. Never auto-promotes (spec §2.2)."""
    evaluation = await evaluate_and_store(session, user, persist=True)
    await write_audit_log(
        session,
        event_type=AuditEventType.MODE_PROMOTION_REQUEST,
        action="REQUEST",
        user_id=user.id,
        detail={"target_mode": body.target_mode, "passed": evaluation.passed},
    )
    if not evaluation.passed:
        return {
            "eligible": False,
            "status": "LOCKED",
            "failed_rules": evaluation.failed_rules,
            "message": "Promotion locked: one or more critical rules failed.",
        }
    return {
        "eligible": True,
        "status": "ELIGIBLE",
        "target_mode": body.target_mode,
        "required_steps": [
            "Review the readiness report",
            "Acknowledge the risks",
            "Confirm the promotion",
            "Authenticate the broker connection",
            "Confirm account-level risk limits",
            "Activate the new mode",
        ],
        "message": "Eligible to request promotion. Explicit confirmation is required.",
    }


@router.post("/mode/promotion-confirm")
async def promotion_confirm(
    body: PromotionRequest,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> dict:
    """Step 2: explicit confirmation. Live modes remain blocked in this build."""
    settings = get_settings()
    if not body.acknowledge_risks:
        raise HTTPException(status_code=400, detail="You must acknowledge the risks to proceed.")

    try:
        target = TradingMode(body.target_mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid target mode") from exc

    evaluation = await evaluate_and_store(session, user, persist=False)
    if not evaluation.passed:
        raise HTTPException(status_code=409, detail="Promotion locked: critical rules failed.")

    # Live modes can NEVER be activated without the master switch AND a real,
    # verified live provider — which is intentionally impossible in this build.
    if target.is_live and not settings.live_execution_possible:
        await write_audit_log(
            session,
            event_type=AuditEventType.MODE_PROMOTION_APPROVAL,
            action="BLOCKED_LIVE",
            user_id=user.id,
            severity=Severity.HIGH,
            detail={"target_mode": target.value, "reason": "live execution not available"},
        )
        raise HTTPException(
            status_code=403,
            detail=(
                "Live trading cannot be activated: LIVE_TRADING_ENABLED is false and no verified "
                "Robinhood options provider is available (equities-only as of 2026-06)."
            ),
        )

    # SHADOW is allowed (no real money). Apply the promotion.
    user.current_mode = target.value
    await write_audit_log(
        session,
        event_type=AuditEventType.MODE_PROMOTION_APPROVAL,
        action="ACTIVATE",
        user_id=user.id,
        severity=Severity.HIGH,
        detail={"target_mode": target.value},
    )
    return {"activated": True, "current_mode": user.current_mode}
