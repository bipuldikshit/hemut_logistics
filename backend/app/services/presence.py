"""Presence service — manages online/offline/away status via Redis."""

import logging
from app.core.redis import redis_manager

logger = logging.getLogger(__name__)


async def set_presence(user_id: str, status: str = "online"):
    """Set user presence and publish the change."""
    await redis_manager.set_user_online(user_id, status)
    await redis_manager.publish("presence", {
        "type": "presence.update",
        "data": {"user_id": user_id, "status": status},
    })


async def get_presence(user_id: str) -> str:
    """Get user presence status."""
    return await redis_manager.get_user_status(user_id)


async def get_bulk_presence(user_ids: list[str]) -> dict[str, str]:
    """Get presence for multiple users."""
    return await redis_manager.get_bulk_presence(user_ids)


async def remove_presence(user_id: str):
    """Remove presence (set offline) and publish the change."""
    await redis_manager.remove_user_presence(user_id)
    await redis_manager.publish("presence", {
        "type": "presence.update",
        "data": {"user_id": user_id, "status": "offline"},
    })
