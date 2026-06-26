from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import AuditEventType, ModelStatus, Severity

from ...core.audit import write_audit_log
from ...db.models import ModelVersion, User
from ..deps import get_current_user, get_session, require_admin

router = APIRouter(prefix="/api/v1/models", tags=["models"])


def _model_to_dict(m: ModelVersion) -> dict:
    return {
        "id": str(m.id),
        "model_name": m.model_name,
        "semantic_version": m.semantic_version,
        "status": m.status,
        "features": m.features_json,
        "metrics": m.metrics_json,
        "promoted_at": m.promoted_at.isoformat() if m.promoted_at else None,
        "retired_at": m.retired_at.isoformat() if m.retired_at else None,
        "created_at": m.created_at.isoformat(),
    }


@router.get("")
async def list_models(
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> dict:
    rows = await session.execute(select(ModelVersion).order_by(ModelVersion.created_at.desc()))
    return {"items": [_model_to_dict(m) for m in rows.scalars().all()]}


@router.post("/{model_id}/promote")
async def promote_model(
    model_id: UUID,
    session: AsyncSession = Depends(get_session),
    admin: User = Depends(require_admin),
) -> dict:
    model = await session.get(ModelVersion, model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Model not found")
    # Demote the current champion (one champion at a time).
    current = (
        (
            await session.execute(
                select(ModelVersion).where(ModelVersion.status == ModelStatus.CHAMPION.value)
            )
        )
        .scalars()
        .all()
    )
    for c in current:
        c.status = ModelStatus.RETIRED.value
        c.retired_at = datetime.now(UTC)
    model.status = ModelStatus.CHAMPION.value
    model.promoted_at = datetime.now(UTC)
    await write_audit_log(
        session,
        event_type=AuditEventType.MODEL_PROMOTION,
        action="PROMOTE",
        user_id=admin.id,
        severity=Severity.HIGH,
        entity_type="model_version",
        entity_id=str(model.id),
        detail={"model": model.model_name, "version": model.semantic_version},
    )
    return _model_to_dict(model)


@router.post("/{model_id}/retire")
async def retire_model(
    model_id: UUID,
    session: AsyncSession = Depends(get_session),
    admin: User = Depends(require_admin),
) -> dict:
    model = await session.get(ModelVersion, model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Model not found")
    model.status = ModelStatus.RETIRED.value
    model.retired_at = datetime.now(UTC)
    await write_audit_log(
        session,
        event_type=AuditEventType.MODEL_PROMOTION,
        action="RETIRE",
        user_id=admin.id,
        severity=Severity.HIGH,
        entity_type="model_version",
        entity_id=str(model.id),
        detail={},
    )
    return _model_to_dict(model)
