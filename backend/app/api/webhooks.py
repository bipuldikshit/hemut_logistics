"""Webhook configuration endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.db.session import get_db
from app.db.models import WebhookConfig
from app.core.security import get_current_user

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


class WebhookConfigRequest(BaseModel):
    url: str
    event_type: str = "shipment_mention"


@router.get("")
async def list_webhooks(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all webhook configurations."""
    result = await db.execute(select(WebhookConfig))
    configs = result.scalars().all()
    return [
        {
            "id": c.id,
            "url": c.url,
            "event_type": c.event_type,
            "is_active": c.is_active,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in configs
    ]


@router.post("", status_code=201)
async def create_webhook(
    data: WebhookConfigRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new webhook configuration."""
    config = WebhookConfig(
        url=data.url,
        event_type=data.event_type,
    )
    db.add(config)
    await db.flush()

    return {
        "id": config.id,
        "url": config.url,
        "event_type": config.event_type,
        "is_active": config.is_active,
    }


@router.delete("/{webhook_id}")
async def delete_webhook(
    webhook_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a webhook configuration."""
    result = await db.execute(
        select(WebhookConfig).where(WebhookConfig.id == webhook_id)
    )
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(status_code=404, detail="Webhook not found")

    await db.delete(config)
    return {"message": "Webhook deleted"}
