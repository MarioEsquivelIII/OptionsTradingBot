from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import AnalysisStatus, AuditEventType

from ...core.audit import write_audit_log
from ...core.providers import Providers
from ...db.models import User, UserIdea
from ...services import AnalysisService
from ..deps import get_current_user, get_providers_dep, get_session
from ..schemas import AnalysisRunRequest, UserIdeaRequest
from ..serializers import recommendation_to_dict

router = APIRouter(prefix="/api/v1", tags=["ideas"])


@router.post("/user-ideas")
async def create_idea(
    body: UserIdeaRequest,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
    providers: Providers = Depends(get_providers_dep),
) -> dict:
    idea = UserIdea(
        user_id=user.id,
        ticker=body.ticker.upper(),
        user_thesis=body.user_thesis,
        requested_direction=body.requested_direction,
        allowed_strategy_types=body.allowed_strategy_types,
        maximum_risk=body.maximum_risk,
        submitted_at=datetime.now(UTC),
        analysis_status=AnalysisStatus.ANALYZING.value,
    )
    session.add(idea)
    await session.flush()
    await write_audit_log(
        session,
        event_type=AuditEventType.TRADE_RECOMMENDATION,
        action="SUBMIT_IDEA",
        user_id=user.id,
        entity_type="user_idea",
        entity_id=str(idea.id),
        detail={"ticker": idea.ticker, "direction": body.requested_direction},
    )

    # Run analysis synchronously (small + deterministic).
    analysis = AnalysisService(session, providers)
    output = await analysis.analyze_ticker(
        user,
        idea.ticker,
        requested_direction=body.requested_direction,
        user_thesis=body.user_thesis,
        user_idea_id=idea.id,
    )
    return {
        "idea_id": str(idea.id),
        "analysis_status": "COMPLETED",
        "action": output.action.value,
        "recommendation": recommendation_to_dict(output.recommendation, output.signal),
    }


@router.get("/user-ideas")
async def list_ideas(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    rows = await session.execute(
        select(UserIdea).where(UserIdea.user_id == user.id).order_by(UserIdea.submitted_at.desc())
    )
    ideas = rows.scalars().all()
    return {
        "items": [
            {
                "id": str(i.id),
                "ticker": i.ticker,
                "user_thesis": i.user_thesis,
                "requested_direction": i.requested_direction,
                "analysis_status": i.analysis_status,
                "linked_recommendation_id": str(i.linked_recommendation_id)
                if i.linked_recommendation_id
                else None,
                "submitted_at": i.submitted_at.isoformat(),
            }
            for i in ideas
        ]
    }


@router.post("/analysis/run")
async def run_analysis(
    body: AnalysisRunRequest,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
    providers: Providers = Depends(get_providers_dep),
) -> dict:
    analysis = AnalysisService(session, providers)
    output = await analysis.analyze_ticker(
        user,
        body.ticker,
        requested_direction=body.requested_direction,
        user_thesis=body.user_thesis,
    )
    return {
        "action": output.action.value,
        "recommendation": recommendation_to_dict(output.recommendation, output.signal),
        "rejected_contracts": output.rejected_contracts[:10],
    }
