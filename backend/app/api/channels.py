"""Channel endpoints: CRUD, join/leave, DM creation."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.db.models import Channel, Membership, User, Message
from app.core.security import get_current_user
from app.core.redis import redis_manager
from app.schemas.channel import CreateChannelRequest, CreateDMRequest

router = APIRouter(prefix="/api/channels", tags=["channels"])


@router.get("")
async def list_channels(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all channels the current user has joined, with unread counts."""
    # Get user's memberships
    result = await db.execute(
        select(Membership)
        .where(Membership.user_id == current_user["id"])
        .options(selectinload(Membership.channel))
    )
    memberships = result.scalars().all()

    channels = []
    for membership in memberships:
        channel = membership.channel

        # Count unread messages (messages after last_read_at)
        unread_result = await db.execute(
            select(func.count(Message.id)).where(
                and_(
                    Message.channel_id == channel.id,
                    Message.created_at > membership.last_read_at,
                    Message.sender_id != current_user["id"],
                )
            )
        )
        unread_count = unread_result.scalar() or 0

        # Also check Redis for additional unreads
        redis_unread = await redis_manager.get_unread_count(current_user["id"], channel.id)
        total_unread = max(unread_count, redis_unread)

        # Get member count
        member_count_result = await db.execute(
            select(func.count(Membership.id)).where(Membership.channel_id == channel.id)
        )
        member_count = member_count_result.scalar() or 0

        # For DMs, get the other user's info
        channel_data = channel.to_dict()
        channel_data["unread_count"] = total_unread
        channel_data["member_count"] = member_count

        if channel.is_dm:
            other_member = await db.execute(
                select(User)
                .join(Membership, Membership.user_id == User.id)
                .where(
                    and_(
                        Membership.channel_id == channel.id,
                        Membership.user_id != current_user["id"],
                    )
                )
            )
            other_user = other_member.scalar_one_or_none()
            if other_user:
                channel_data["dm_user"] = other_user.to_dict()

        channels.append(channel_data)

    return channels


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_channel(
    data: CreateChannelRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new channel and automatically join the creator."""
    # Check if channel name exists
    existing = await db.execute(
        select(Channel).where(and_(Channel.name == data.name, Channel.is_dm == False))
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Channel name already exists",
        )

    channel = Channel(
        name=data.name,
        description=data.description,
        is_dm=False,
        created_by=current_user["id"],
    )
    db.add(channel)
    await db.flush()

    # Auto-join creator
    membership = Membership(
        user_id=current_user["id"],
        channel_id=channel.id,
    )
    db.add(membership)
    await db.flush()

    return channel.to_dict()


@router.get("/{channel_id}")
async def get_channel(
    channel_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get channel details including members."""
    result = await db.execute(select(Channel).where(Channel.id == channel_id))
    channel = result.scalar_one_or_none()
    if not channel:
        raise HTTPException(status_code=404, detail="Channel not found")

    # Get members
    members_result = await db.execute(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.channel_id == channel_id)
    )
    members = members_result.scalars().all()

    channel_data = channel.to_dict()
    channel_data["members"] = [m.to_dict() for m in members]
    channel_data["member_count"] = len(members)

    return channel_data


@router.post("/{channel_id}/join")
async def join_channel(
    channel_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Join an existing channel."""
    # Verify channel exists
    result = await db.execute(select(Channel).where(Channel.id == channel_id))
    channel = result.scalar_one_or_none()
    if not channel:
        raise HTTPException(status_code=404, detail="Channel not found")

    if channel.is_dm:
        raise HTTPException(status_code=400, detail="Cannot join a DM channel")

    # Check if already a member
    existing = await db.execute(
        select(Membership).where(
            and_(
                Membership.user_id == current_user["id"],
                Membership.channel_id == channel_id,
            )
        )
    )
    if existing.scalar_one_or_none():
        return {"message": "Already a member"}

    membership = Membership(
        user_id=current_user["id"],
        channel_id=channel_id,
    )
    db.add(membership)
    await db.flush()

    # Post system message
    system_msg = Message(
        channel_id=channel_id,
        sender_id=current_user["id"],
        content=f"{current_user['username']} joined the channel",
        message_type="system",
    )
    db.add(system_msg)

    return {"message": "Joined channel successfully"}


@router.post("/{channel_id}/leave")
async def leave_channel(
    channel_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Leave a channel."""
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
        raise HTTPException(status_code=400, detail="Not a member of this channel")

    await db.delete(membership)

    # Post system message
    system_msg = Message(
        channel_id=channel_id,
        sender_id=current_user["id"],
        content=f"{current_user['username']} left the channel",
        message_type="system",
    )
    db.add(system_msg)

    return {"message": "Left channel successfully"}


@router.post("/dm", status_code=status.HTTP_201_CREATED)
async def create_or_get_dm(
    data: CreateDMRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create or get existing DM channel between current user and target user."""
    if data.user_id == current_user["id"]:
        raise HTTPException(status_code=400, detail="Cannot DM yourself")

    # Verify target user exists
    target_result = await db.execute(select(User).where(User.id == data.user_id))
    target_user = target_result.scalar_one_or_none()
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    # Check if DM channel already exists between these two users
    existing_dm = await db.execute(
        select(Channel)
        .join(Membership, Membership.channel_id == Channel.id)
        .where(
            and_(
                Channel.is_dm == True,
                Membership.user_id == current_user["id"],
            )
        )
    )
    my_dm_channels = existing_dm.scalars().all()

    for dm_channel in my_dm_channels:
        # Check if target user is also a member
        target_membership = await db.execute(
            select(Membership).where(
                and_(
                    Membership.channel_id == dm_channel.id,
                    Membership.user_id == data.user_id,
                )
            )
        )
        if target_membership.scalar_one_or_none():
            channel_data = dm_channel.to_dict()
            channel_data["dm_user"] = target_user.to_dict()
            return channel_data

    # Create new DM channel
    dm_channel = Channel(
        name=f"dm-{current_user['username']}-{target_user.username}",
        is_dm=True,
        created_by=current_user["id"],
    )
    db.add(dm_channel)
    await db.flush()

    # Add both users as members
    for uid in [current_user["id"], data.user_id]:
        membership = Membership(user_id=uid, channel_id=dm_channel.id)
        db.add(membership)

    await db.flush()

    channel_data = dm_channel.to_dict()
    channel_data["dm_user"] = target_user.to_dict()
    return channel_data


@router.get("/browse/all")
async def browse_all_channels(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Browse all public channels (for joining)."""
    result = await db.execute(
        select(Channel).where(Channel.is_dm == False)
    )
    channels = result.scalars().all()

    channel_list = []
    for channel in channels:
        # Check membership
        membership_result = await db.execute(
            select(Membership).where(
                and_(
                    Membership.user_id == current_user["id"],
                    Membership.channel_id == channel.id,
                )
            )
        )
        is_member = membership_result.scalar_one_or_none() is not None

        # Get member count
        member_count_result = await db.execute(
            select(func.count(Membership.id)).where(Membership.channel_id == channel.id)
        )

        data = channel.to_dict()
        data["is_member"] = is_member
        data["member_count"] = member_count_result.scalar() or 0
        channel_list.append(data)

    return channel_list
