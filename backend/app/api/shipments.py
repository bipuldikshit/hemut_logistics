"""Shipment endpoints: mock shipment lookup."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.db.session import get_db
from app.db.models import Shipment
from app.core.security import get_current_user

router = APIRouter(prefix="/api/shipments", tags=["shipments"])


@router.get("/{tracking_id}")
async def get_shipment(
    tracking_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Look up a shipment by tracking ID."""
    result = await db.execute(
        select(Shipment).where(Shipment.tracking_id == tracking_id)
    )
    shipment = result.scalar_one_or_none()

    if not shipment:
        raise HTTPException(status_code=404, detail=f"Shipment {tracking_id} not found")

    return shipment.to_dict()


@router.get("")
async def list_shipments(
    status: str | None = Query(None, description="Filter by status"),
    limit: int = Query(20, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List shipments with optional status filter."""
    query = select(Shipment).order_by(Shipment.created_at.desc()).limit(limit)

    if status:
        query = query.where(Shipment.status == status)

    result = await db.execute(query)
    shipments = result.scalars().all()

    return [s.to_dict() for s in shipments]
