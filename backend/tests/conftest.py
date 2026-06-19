"""Test configuration and fixtures.

Handles:
- SQLite test database (no PostgreSQL dependency)
- JSONB → JSON type swap for SQLite compatibility
- Redis mocking (in-memory, no external service)
- WebSocket manager mocking
"""

import asyncio
import os
import sys
import pytest
import pytest_asyncio
from unittest.mock import AsyncMock, MagicMock

# ── CRITICAL: Patch JSONB BEFORE any model imports ──────────────────
# SQLite doesn't support PostgreSQL JSONB. We must swap the type at the
# dialect module level before SQLAlchemy processes the model declarations.
import sqlalchemy
from sqlalchemy import JSON
import sqlalchemy.dialects.postgresql as pg_dialect

# Replace the JSONB class with JSON so all Column(..., JSONB, ...) uses JSON
pg_dialect.JSONB = JSON
pg_dialect.json.JSONB = JSON

# Also need UUID → String(36) since SQLite doesn't have native UUID
# But we already use String(36) in models, so UUID import is just for type column
# The models use String(36) primary keys so this is already handled

# Now safe to import models and app
from app.db.models import Base
from app.db.session import get_db
from app.core.security import hash_password, create_access_token

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

# Use SQLite for tests (no PostgreSQL dependency)
TEST_DATABASE_URL = "sqlite+aiosqlite:///./test.db"

test_engine = create_async_engine(TEST_DATABASE_URL, echo=False)
TestSessionLocal = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)


# ── Mock Redis ──────────────────────────────────────────────────────
class MockRedisManager:
    """In-memory mock for Redis — no external service needed for tests."""

    def __init__(self):
        self._data = {}

    async def connect(self):
        pass

    async def disconnect(self):
        pass

    @property
    def client(self):
        mock = MagicMock()
        mock.ping = AsyncMock(return_value=True)
        return mock

    async def publish(self, channel, message):
        pass

    async def subscribe(self, channel):
        mock = MagicMock()
        mock.listen = AsyncMock(return_value=iter([]))
        return mock

    async def set_user_online(self, user_id, status="online"):
        self._data[f"presence:{user_id}"] = status

    async def get_user_status(self, user_id):
        return self._data.get(f"presence:{user_id}", "offline")

    async def get_bulk_presence(self, user_ids):
        return {uid: self._data.get(f"presence:{uid}", "offline") for uid in user_ids}

    async def remove_user_presence(self, user_id):
        self._data.pop(f"presence:{user_id}", None)

    async def increment_unread(self, channel_id, user_id):
        key = f"unread:{user_id}:{channel_id}"
        self._data[key] = self._data.get(key, 0) + 1

    async def get_unread_count(self, user_id, channel_id):
        return self._data.get(f"unread:{user_id}:{channel_id}", 0)

    async def clear_unread(self, user_id, channel_id):
        self._data.pop(f"unread:{user_id}:{channel_id}", None)

    async def check_rate_limit(self, key, max_requests, window_seconds):
        return True

    async def cache_set(self, key, value, ttl=300):
        self._data[key] = value

    async def cache_get(self, key):
        return self._data.get(key)


# Replace global redis_manager with mock
mock_redis = MockRedisManager()

import app.core.redis as redis_module
redis_module.redis_manager = mock_redis

# Replace in services that import redis_manager
import app.services.presence as presence_module
presence_module.redis_manager = mock_redis

# Import app AFTER all patches are applied
from app.main import app  # noqa: E402

# Mock the WebSocket manager's start/stop to be no-ops
import app.websocket.manager as ws_module
ws_module.ws_manager._channel_listeners = {}
ws_module.ws_manager._presence_listener = None


# ── Fixtures ────────────────────────────────────────────────────────

@pytest_asyncio.fixture(autouse=True)
async def setup_db():
    """Create and drop tables for each test."""
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def db_session():
    """Get a test database session."""
    async with TestSessionLocal() as session:
        yield session


async def override_get_db():
    """Override database dependency for tests."""
    async with TestSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# Override the database dependency
app.dependency_overrides[get_db] = override_get_db


@pytest_asyncio.fixture
async def client():
    """Get an async test client."""
    from httpx import AsyncClient, ASGITransport
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def auth_headers(db_session: AsyncSession):
    """Create a test user and return auth headers."""
    from app.db.models import User

    user = User(
        username="testuser",
        email="test@example.com",
        password_hash=hash_password("testpass123"),
        display_name="Test User",
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    token = create_access_token(user.id, user.username)
    return {"Authorization": f"Bearer {token}"}, user


@pytest_asyncio.fixture
async def test_user(db_session: AsyncSession):
    """Create and return a test user."""
    from app.db.models import User

    user = User(
        username="testuser2",
        email="test2@example.com",
        password_hash=hash_password("testpass123"),
        display_name="Test User 2",
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user
