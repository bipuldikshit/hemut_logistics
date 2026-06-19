"""Message endpoints: post, fetch with pagination, search, mark as read."""

import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func, or_

from app.db.session import get_db
from app.db.models import Message, Channel, Membership, User
from app.core.security import get_current_user
from app.core.redis import redis_manager
from app.schemas.message import SendMessageRequest

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/channels", tags=["messages"])


@router.get("/{channel_id}/messages")
async def get_messages(
    channel_id: str,
    cursor: str | None = Query(None, description="Cursor for pagination (message ID)"),
    limit: int = Query(50, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fetch messages with cursor-based pagination (newest first)."""
    # Verify membership
    membership = await db.execute(
        select(Membership).where(
            and_(
                Membership.user_id == current_user["id"],
                Membership.channel_id == channel_id,
            )
        )
    )
    if not membership.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="Not a member of this channel")

    # Build query
    query = (
        select(Message)
        .where(Message.channel_id == channel_id)
        .order_by(Message.created_at.desc())
    )

    # Apply cursor (fetch messages older than cursor)
    if cursor:
        cursor_msg = await db.execute(select(Message).where(Message.id == cursor))
        cursor_message = cursor_msg.scalar_one_or_none()
        if cursor_message:
            query = query.where(Message.created_at < cursor_message.created_at)

    # Fetch one extra to determine if there are more
    query = query.limit(limit + 1)
    result = await db.execute(query)
    messages = result.scalars().all()

    has_more = len(messages) > limit
    messages = messages[:limit]

    # Enrich with sender info
    enriched = []
    for msg in messages:
        sender_result = await db.execute(select(User).where(User.id == msg.sender_id))
        sender = sender_result.scalar_one_or_none()

        msg_data = msg.to_dict()
        if sender:
            msg_data["sender"] = {
                "id": sender.id,
                "username": sender.username,
                "display_name": sender.display_name or sender.username,
                "avatar_url": sender.avatar_url,
            }
        enriched.append(msg_data)

    # Reverse to chronological order for display
    enriched.reverse()

    return {
        "messages": enriched,
        "has_more": has_more,
        "next_cursor": messages[-1].id if messages and has_more else None,
    }


@router.post("/{channel_id}/messages", status_code=201)
async def send_message(
    channel_id: str,
    data: SendMessageRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Post a new message to a channel."""
    # Verify membership
    membership_result = await db.execute(
        select(Membership).where(
            and_(
                Membership.user_id == current_user["id"],
                Membership.channel_id == channel_id,
            )
        )
    )
    if not membership_result.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="Not a member of this channel")

    # Get sender info
    sender_result = await db.execute(select(User).where(User.id == current_user["id"]))
    sender = sender_result.scalar_one_or_none()

    # Create message
    message = Message(
        channel_id=channel_id,
        sender_id=current_user["id"],
        content=data.content,
        message_type=data.message_type,
        msg_metadata=data.metadata,
    )
    db.add(message)
    await db.flush()

    msg_data = message.to_dict()
    if sender:
        msg_data["sender"] = {
            "id": sender.id,
            "username": sender.username,
            "display_name": sender.display_name or sender.username,
            "avatar_url": sender.avatar_url,
        }

    # Publish to Redis for real-time delivery
    try:
        await redis_manager.publish(f"channel:{channel_id}", {
            "type": "message.new",
            "data": msg_data,
        })

        # Increment unread for all other members
        members_result = await db.execute(
            select(Membership.user_id).where(
                and_(
                    Membership.channel_id == channel_id,
                    Membership.user_id != current_user["id"],
                )
            )
        )
        member_ids = [row[0] for row in members_result.fetchall()]
        for member_id in member_ids:
            await redis_manager.increment_unread(channel_id, member_id)
    except Exception as e:
        logger.warning(f"Failed to publish message to Redis: {e}")

    # Check for shipment-related content and trigger webhook
    shipment_keywords = ["shipment", "tracking", "HMT-", "delivery", "ETA", "delayed"]
    if any(kw.lower() in data.content.lower() for kw in shipment_keywords):
        try:
            from app.services.webhook import trigger_shipment_webhook
            await trigger_shipment_webhook(msg_data)
        except Exception as e:
            logger.warning(f"Webhook trigger failed: {e}")

    return msg_data


@router.post("/{channel_id}/read")
async def mark_as_read(
    channel_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Mark a channel as read (update last_read_at)."""
    result = await db.execute(
        select(Membership).where(
            and_(
                Membership.user_id == current_user["id"],
                Membership.channel_id == channel_id,
            )
        )
    )
    membership = result.scalar_one_or_none()
    if not membership:
        raise HTTPException(status_code=403, detail="Not a member of this channel")

    membership.last_read_at = datetime.now(timezone.utc)

    # Clear Redis unread counter
    await redis_manager.clear_unread(current_user["id"], channel_id)

    return {"message": "Channel marked as read"}


@router.get("/{channel_id}/messages/search")
async def search_messages(
    channel_id: str,
    q: str = Query(..., min_length=1, description="Search query"),
    limit: int = Query(20, ge=1, le=50),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Search messages in a channel."""
    # Verify membership
    membership = await db.execute(
        select(Membership).where(
            and_(
                Membership.user_id == current_user["id"],
                Membership.channel_id == channel_id,
            )
        )
    )
    if not membership.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="Not a member of this channel")

    result = await db.execute(
        select(Message)
        .where(
            and_(
                Message.channel_id == channel_id,
                Message.content.ilike(f"%{q}%"),
            )
        )
        .order_by(Message.created_at.desc())
        .limit(limit)
    )
    messages = result.scalars().all()

    enriched = []
    for msg in messages:
        sender_result = await db.execute(select(User).where(User.id == msg.sender_id))
        sender = sender_result.scalar_one_or_none()
        msg_data = msg.to_dict()
        if sender:
            msg_data["sender"] = {
                "id": sender.id,
                "username": sender.username,
                "display_name": sender.display_name or sender.username,
                "avatar_url": sender.avatar_url,
            }
        enriched.append(msg_data)

    return {"messages": enriched, "count": len(enriched)}
