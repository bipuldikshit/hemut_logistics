"""Redis connection manager for pub/sub and caching."""

import json
import logging
from typing import Optional, Callable, Any

import redis.asyncio as aioredis

from app.core.config import settings

logger = logging.getLogger(__name__)


class RedisManager:
    """Manages Redis connections for pub/sub and caching."""

    def __init__(self):
        self._redis: Optional[aioredis.Redis] = None
        self._pubsub: Optional[aioredis.client.PubSub] = None

    async def connect(self):
        """Initialize Redis connection."""
        self._redis = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
        logger.info("Connected to Redis")

    async def disconnect(self):
        """Close Redis connection."""
        if self._pubsub:
            await self._pubsub.close()
        if self._redis:
            await self._redis.close()
        logger.info("Disconnected from Redis")

    @property
    def client(self) -> aioredis.Redis:
        """Get the Redis client."""
        if self._redis is None:
            raise RuntimeError("Redis not connected. Call connect() first.")
        return self._redis

    # ── Pub/Sub ──────────────────────────────────────────────────────────

    async def publish(self, channel: str, message: dict):
        """Publish a message to a Redis channel."""
        await self.client.publish(channel, json.dumps(message))

    async def subscribe(self, channel: str) -> aioredis.client.PubSub:
        """Subscribe to a Redis channel."""
        pubsub = self.client.pubsub()
        await pubsub.subscribe(channel)
        return pubsub

    # ── Presence Cache ──────────────────────────────────────────────────

    async def set_user_online(self, user_id: str, status: str = "online"):
        """Set user presence status with TTL."""
        key = f"presence:{user_id}"
        await self.client.set(key, status, ex=120)  # 2 min TTL

    async def get_user_status(self, user_id: str) -> str:
        """Get user presence status."""
        key = f"presence:{user_id}"
        status = await self.client.get(key)
        return status or "offline"

    async def get_bulk_presence(self, user_ids: list[str]) -> dict[str, str]:
        """Get presence status for multiple users."""
        if not user_ids:
            return {}
        pipe = self.client.pipeline()
        for uid in user_ids:
            pipe.get(f"presence:{uid}")
        results = await pipe.execute()
        return {uid: (status or "offline") for uid, status in zip(user_ids, results)}

    async def remove_user_presence(self, user_id: str):
        """Remove user presence (set offline)."""
        await self.client.delete(f"presence:{user_id}")

    # ── Unread Counters ─────────────────────────────────────────────────

    async def increment_unread(self, channel_id: str, user_id: str):
        """Increment unread count for a user in a channel."""
        key = f"unread:{user_id}:{channel_id}"
        await self.client.incr(key)

    async def get_unread_count(self, user_id: str, channel_id: str) -> int:
        """Get unread count for a user in a channel."""
        key = f"unread:{user_id}:{channel_id}"
        count = await self.client.get(key)
        return int(count) if count else 0

    async def clear_unread(self, user_id: str, channel_id: str):
        """Clear unread count when user reads a channel."""
        key = f"unread:{user_id}:{channel_id}"
        await self.client.delete(key)

    # ── Rate Limiting ───────────────────────────────────────────────────

    async def check_rate_limit(self, key: str, max_requests: int, window_seconds: int) -> bool:
        """Check if a rate limit has been exceeded. Returns True if allowed."""
        current = await self.client.get(key)
        if current and int(current) >= max_requests:
            return False
        pipe = self.client.pipeline()
        pipe.incr(key)
        pipe.expire(key, window_seconds)
        await pipe.execute()
        return True

    # ── Generic Cache ───────────────────────────────────────────────────

    async def cache_set(self, key: str, value: Any, ttl: int = 300):
        """Set a cached value with TTL."""
        await self.client.set(key, json.dumps(value), ex=ttl)

    async def cache_get(self, key: str) -> Optional[Any]:
        """Get a cached value."""
        data = await self.client.get(key)
        return json.loads(data) if data else None


# Global instance
redis_manager = RedisManager()
