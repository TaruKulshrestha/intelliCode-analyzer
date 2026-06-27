import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.auth import verify_api_key
from app.models.schemas import (
    CreateSuppressionRequest,
    StoredSuppression,
    SuppressionAnalytics,
    SuppressionListResponse,
)
from app.routes.analyze import limiter
from app.services.workspace_suppressions import (
    create_suppression,
    delete_suppression,
    get_suppression_analytics,
    list_suppressions,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/suppressions", dependencies=[Depends(verify_api_key)])


@router.post("", response_model=StoredSuppression)
@limiter.limit("60/minute")
async def mark_false_positive(
    request: Request,
    payload: CreateSuppressionRequest,
    workspace_id: str = Depends(verify_api_key),
):
    if not payload.rule_id.strip():
        raise HTTPException(status_code=400, detail="rule_id is required")
    if payload.reason not in ("false_positive", "wont_fix"):
        raise HTTPException(status_code=400, detail="reason must be false_positive or wont_fix")
    try:
        return await create_suppression(workspace_id, payload)
    except Exception as exc:
        logger.error("Create suppression error: %s", exc)
        raise HTTPException(status_code=500, detail="Failed to store suppression") from exc


@router.get("", response_model=SuppressionListResponse)
async def get_suppressions(workspace_id: str = Depends(verify_api_key)):
    items = await list_suppressions(workspace_id)
    return SuppressionListResponse(items=items, total=len(items))


@router.get("/analytics", response_model=SuppressionAnalytics)
async def suppression_analytics(
    workspace_id: str = Depends(verify_api_key),
    limit: int = Query(10, ge=1, le=50),
):
    return await get_suppression_analytics(workspace_id, limit=limit)


@router.delete("/{suppression_id}")
async def remove_suppression(
    suppression_id: str,
    workspace_id: str = Depends(verify_api_key),
):
    removed = await delete_suppression(suppression_id, workspace_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Suppression not found")
    return {"ok": True, "id": suppression_id}
