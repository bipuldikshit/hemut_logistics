"""Hemut Logistics — FastAPI Application Entry Point.

A real-time logistics collaboration platform with:
- REST API for auth, channels, messages, shipments
- WebSocket server for real-time messaging and presence
- AI integration for thread summarization and RAG Q&A
- Redis pub/sub for cross-worker message fan-out
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.redis import redis_manager
from app.db.models import Base
from app.db.session import async_engine
from app.websocket.manager import ws_manager
from app.websocket.handlers import websocket_endpoint
from app.api import auth, channels, messages, shipments, users, ai, webhooks

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown lifecycle."""
    # Startup
    logger.info("Starting Hemut Logistics Backend...")

    # Create tables (for development; use Alembic in production)
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables created/verified.")

    # Connect Redis
    await redis_manager.connect()
    logger.info("Redis connected.")

    # Start WebSocket manager
    await ws_manager.start()
    logger.info("WebSocket manager started.")

    # Seed database
    try:
        from app.seed import seed_database
        await seed_database()
    except Exception as e:
        logger.warning(f"Seed skipped: {e}")

    logger.info("Hemut Logistics Backend ready!")

    yield

    # Shutdown
    logger.info("Shutting down...")
    await ws_manager.stop()
    await redis_manager.disconnect()


# Create FastAPI app
app = FastAPI(
    title="Hemut Logistics API",
    description="Real-Time Logistics Collaboration Platform",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API routers
app.include_router(auth.router)
app.include_router(channels.router)
app.include_router(messages.router)
app.include_router(shipments.router)
app.include_router(users.router)
app.include_router(ai.router)
app.include_router(webhooks.router)

# WebSocket endpoint
app.websocket("/ws")(websocket_endpoint)


@app.get("/")
async def root():
    """Health check endpoint."""
    return {
        "service": "Hemut Logistics API",
        "version": "1.0.0",
        "status": "operational",
    }


@app.get("/health")
async def health():
    """Detailed health check."""
    redis_ok = False
    try:
        await redis_manager.client.ping()
        redis_ok = True
    except Exception:
        pass

    return {
        "status": "healthy" if redis_ok else "degraded",
        "redis": "connected" if redis_ok else "disconnected",
    }
