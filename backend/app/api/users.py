"""User endpoints: list, search, profile."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_

from app.db.session import get_db
from app.db.models import User
from app.core.security import get_current_user
from app.core.redis import redis_manager

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("")
async def list_users(
    q: str | None = Query(None, description="Search query"),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List or search users."""
    query = select(User)

    if q:
        query = query.where(
            or_(
                User.username.ilike(f"%{q}%"),
                User.display_name.ilike(f"%{q}%"),
            )
        )

    query = query.order_by(User.username).limit(50)
    result = await db.execute(query)
    users = result.scalars().all()

    # Get presence from Redis
    user_ids = [u.id for u in users]
    presence = await redis_manager.get_bulk_presence(user_ids)

    user_list = []
    for user in users:
        user_data = user.to_dict()
        user_data["status"] = presence.get(user.id, "offline")
        user_list.append(user_data)

    return user_list


@router.get("/{user_id}")
async def get_user(
    user_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get user profile by ID."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    user_data = user.to_dict()
    user_data["status"] = await redis_manager.get_user_status(user.id)
    return user_data
