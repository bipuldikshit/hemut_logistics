"""WebSocket endpoint handlers.

Supports:
- message.send: Client sends a message through WebSocket
- typing.start / typing.stop: Typing indicators
- presence.update: Status changes (online/away)
- heartbeat: Connection keepalive
- subscribe: Subscribe to additional channels
"""

import json
import logging
import asyncio

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import select, and_

from app.core.security import decode_token
from app.db.session import AsyncSessionLocal
from app.db.models import Message, Membership, User
from app.websocket.manager import ws_manager
from app.core.redis import redis_manager
from app.services.presence import set_presence

logger = logging.getLogger(__name__)


async def websocket_endpoint(websocket: WebSocket):
    """Main WebSocket endpoint handler."""
    user_id = None

    try:
        # Authenticate via query parameter token
        token = websocket.query_params.get("token")
        if not token:
            await websocket.close(code=4001, reason="Missing token")
            return

        try:
            payload = decode_token(token)
            user_id = payload.get("sub")
            username = payload.get("username")
        except Exception:
            await websocket.close(code=4001, reason="Invalid token")
            return

        # Get user's channel memberships
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(Membership.channel_id).where(Membership.user_id == user_id)
            )
            channel_ids = [row[0] for row in result.fetchall()]

        # Connect and subscribe
        await ws_manager.connect(websocket, user_id, channel_ids)

        # Send initial presence sync
        online_users = ws_manager.get_online_users()
        if online_users:
            presence = await redis_manager.get_bulk_presence(online_users)
            await websocket.send_json({
                "type": "presence.sync",
                "data": presence,
            })

        # Message loop
        while True:
            try:
                raw_data = await asyncio.wait_for(websocket.receive_text(), timeout=60)
                data = json.loads(raw_data)
                msg_type = data.get("type")

                if msg_type == "heartbeat":
                    # Refresh presence TTL
                    await set_presence(user_id, "online")
                    await websocket.send_json({"type": "heartbeat_ack"})

                elif msg_type == "typing.start":
                    channel_id = data.get("channel_id")
                    if channel_id:
                        await ws_manager.broadcast_to_channel(
                            channel_id,
                            {
                                "type": "typing.start",
                                "data": {"user_id": user_id, "username": username, "channel_id": channel_id},
                            },
                            exclude_user=user_id,
                        )

                elif msg_type == "typing.stop":
                    channel_id = data.get("channel_id")
                    if channel_id:
                        await ws_manager.broadcast_to_channel(
                            channel_id,
                            {
                                "type": "typing.stop",
                                "data": {"user_id": user_id, "username": username, "channel_id": channel_id},
                            },
                            exclude_user=user_id,
                        )

                elif msg_type == "presence.update":
                    status = data.get("status", "online")
                    if status in ("online", "away", "offline"):
                        await set_presence(user_id, status)

                elif msg_type == "subscribe":
                    # Subscribe to a new channel
                    channel_id = data.get("channel_id")
                    if channel_id:
                        await ws_manager._subscribe_to_channel(channel_id, user_id)
                        if user_id not in ws_manager._subscriptions:
                            ws_manager._subscriptions[user_id] = set()
                        ws_manager._subscriptions[user_id].add(channel_id)

                elif msg_type == "message.send":
                    # Send message via WebSocket (alternative to REST)
                    channel_id = data.get("channel_id")
                    content = data.get("content")

                    if channel_id and content:
                        async with AsyncSessionLocal() as db:
                            # Verify membership
                            mem = await db.execute(
                                select(Membership).where(
                                    and_(
                                        Membership.user_id == user_id,
                                        Membership.channel_id == channel_id,
                                    )
                                )
                            )
                            if not mem.scalar_one_or_none():
                                await websocket.send_json({
                                    "type": "error",
                                    "data": {"message": "Not a member of this channel"},
                                })
                                continue

                            # Get sender
                            sender_result = await db.execute(select(User).where(User.id == user_id))
                            sender = sender_result.scalar_one_or_none()

                            # Create message
                            message = Message(
                                channel_id=channel_id,
                                sender_id=user_id,
                                content=content,
                                message_type=data.get("message_type", "text"),
                                msg_metadata=data.get("metadata"),
                            )
                            db.add(message)
                            await db.commit()
                            await db.refresh(message)

                            msg_data = message.to_dict()
                            if sender:
                                msg_data["sender"] = {
                                    "id": sender.id,
                                    "username": sender.username,
                                    "display_name": sender.display_name or sender.username,
                                    "avatar_url": sender.avatar_url,
                                }

                            # Publish to Redis
                            await redis_manager.publish(f"channel:{channel_id}", {
                                "type": "message.new",
                                "data": msg_data,
                            })

            except asyncio.TimeoutError:
                # Send ping on timeout
                try:
                    await websocket.send_json({"type": "ping"})
                except Exception:
                    break
            except json.JSONDecodeError:
                logger.warning(f"Invalid JSON from user {user_id}")
            except WebSocketDisconnect:
                break

    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"WebSocket error for user {user_id}: {e}")
    finally:
        if user_id:
            await ws_manager.disconnect(websocket, user_id)
