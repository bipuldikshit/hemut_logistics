"""Webhook service — fires webhooks when shipment-tagged messages are posted."""

import logging
import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


async def trigger_shipment_webhook(message_data: dict):
    """Fire a webhook when a shipment-related message is posted.

    This is async fire-and-forget with basic error handling.
    In production, would use a proper queue (Celery, SQS) with retries.
    """
    webhook_url = settings.WEBHOOK_URL
    if not webhook_url:
        logger.debug("No webhook URL configured, skipping")
        return

    payload = {
        "event": "shipment_mention",
        "message": {
            "id": message_data.get("id"),
            "channel_id": message_data.get("channel_id"),
            "content": message_data.get("content"),
            "sender": message_data.get("sender", {}).get("username", "unknown"),
            "timestamp": message_data.get("created_at"),
        },
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(webhook_url, json=payload)
            logger.info(f"Webhook fired: {response.status_code}")
    except httpx.TimeoutException:
        logger.warning(f"Webhook timed out: {webhook_url}")
    except Exception as e:
        logger.error(f"Webhook failed: {e}")
