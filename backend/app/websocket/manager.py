"""WebSocket connection manager with Redis pub/sub integration.

Handles:
- Multi-tab support (one user can have multiple connections)
- Channel-scoped Redis pub/sub (messages only go to subscribed users)
- Presence management (online/offline/away transitions)
- Heartbeat/ping-pong for connection health
- Graceful disconnect with cleanup
"""

import json
import asyncio
import logging
from typing import Dict, Set, Optional

from fastapi import WebSocket
from starlette.websockets import WebSocketState

from app.core.redis import redis_manager
from app.services.presence import set_presence, remove_presence

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages WebSocket connections and Redis pub/sub subscriptions."""

    def __init__(self):
        # user_id -> set of WebSocket connections (multi-tab)
        self._connections: Dict[str, Set[WebSocket]] = {}
        # user_id -> set of channel_ids they're subscribed to
        self._subscriptions: Dict[str, Set[str]] = {}
        # channel_id -> asyncio task for Redis subscription
        self._channel_listeners: Dict[str, asyncio.Task] = {}
        # channel_id -> set of user_ids currently subscribed
        self._channel_users: Dict[str, Set[str]] = {}
        # Presence listener task
        self._presence_listener: Optional[asyncio.Task] = None

    async def start(self):
        """Start the presence listener."""
        self._presence_listener = asyncio.create_task(self._listen_presence())

    async def stop(self):
        """Stop all listeners."""
        if self._presence_listener:
            self._presence_listener.cancel()
        for task in self._channel_listeners.values():
            task.cancel()

    async def connect(self, websocket: WebSocket, user_id: str, channel_ids: list[str]):
        """Register a new WebSocket connection."""
        await websocket.accept()

        # Add to connections
        if user_id not in self._connections:
            self._connections[user_id] = set()
        self._connections[user_id].add(websocket)

        # Subscribe to channels
        self._subscriptions[user_id] = set(channel_ids)
        for channel_id in channel_ids:
            await self._subscribe_to_channel(channel_id, user_id)

        # Set presence to online
        await set_presence(user_id, "online")

        logger.info(f"User {user_id} connected. Total connections: {sum(len(s) for s in self._connections.values())}")

    async def disconnect(self, websocket: WebSocket, user_id: str):
        """Remove a WebSocket connection and clean up."""
        if user_id in self._connections:
            self._connections[user_id].discard(websocket)

            # If no more connections for this user, set offline
            if not self._connections[user_id]:
                del self._connections[user_id]
                await remove_presence(user_id)

                # Unsubscribe from channels
                if user_id in self._subscriptions:
                    for channel_id in self._subscriptions[user_id]:
                        self._unsubscribe_from_channel(channel_id, user_id)
                    del self._subscriptions[user_id]

        logger.info(f"User {user_id} disconnected.")

    async def send_to_user(self, user_id: str, message: dict):
        """Send a message to all connections of a user."""
        if user_id in self._connections:
            dead_connections = set()
            for ws in self._connections[user_id]:
                try:
                    if ws.client_state == WebSocketState.CONNECTED:
                        await ws.send_json(message)
                except Exception:
                    dead_connections.add(ws)

            # Clean up dead connections
            for ws in dead_connections:
                self._connections[user_id].discard(ws)

    async def broadcast_to_channel(self, channel_id: str, message: dict, exclude_user: str | None = None):
        """Broadcast a message to all users subscribed to a channel."""
        if channel_id in self._channel_users:
            for user_id in self._channel_users[channel_id]:
                if user_id != exclude_user:
                    await self.send_to_user(user_id, message)

    async def _subscribe_to_channel(self, channel_id: str, user_id: str):
        """Subscribe a user to a Redis channel."""
        if channel_id not in self._channel_users:
            self._channel_users[channel_id] = set()

        self._channel_users[channel_id].add(user_id)

        # Start Redis listener for this channel if not already running
        if channel_id not in self._channel_listeners:
            task = asyncio.create_task(self._listen_channel(channel_id))
            self._channel_listeners[channel_id] = task

    def _unsubscribe_from_channel(self, channel_id: str, user_id: str):
        """Unsubscribe a user from a Redis channel."""
        if channel_id in self._channel_users:
            self._channel_users[channel_id].discard(user_id)

            # Stop listener if no users left
            if not self._channel_users[channel_id]:
                if channel_id in self._channel_listeners:
                    self._channel_listeners[channel_id].cancel()
                    del self._channel_listeners[channel_id]
                del self._channel_users[channel_id]

    async def _listen_channel(self, channel_id: str):
        """Listen for messages on a Redis channel and broadcast to WebSocket clients."""
        try:
            pubsub = await redis_manager.subscribe(f"channel:{channel_id}")
            async for raw_message in pubsub.listen():
                if raw_message["type"] == "message":
                    try:
                        data = json.loads(raw_message["data"])
                        await self.broadcast_to_channel(channel_id, data)
                    except json.JSONDecodeError:
                        logger.warning(f"Invalid message on channel:{channel_id}")
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Channel listener error for {channel_id}: {e}")

    async def _listen_presence(self):
        """Listen for presence updates and broadcast to all connected users."""
        try:
            pubsub = await redis_manager.subscribe("presence")
            async for raw_message in pubsub.listen():
                if raw_message["type"] == "message":
                    try:
                        data = json.loads(raw_message["data"])
                        # Broadcast presence to all connected users
                        for user_id in list(self._connections.keys()):
                            await self.send_to_user(user_id, data)
                    except json.JSONDecodeError:
                        pass
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Presence listener error: {e}")

    def get_online_users(self) -> list[str]:
        """Get list of currently connected user IDs."""
        return list(self._connections.keys())


# Global instance
ws_manager = ConnectionManager()
