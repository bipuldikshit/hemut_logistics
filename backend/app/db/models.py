"""SQLAlchemy database models for Hemut Logistics."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    String,
    Boolean,
    DateTime,
    ForeignKey,
    Text,
    Index,
    UniqueConstraint,
    Enum as SAEnum,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship, declarative_base

Base = declarative_base()


def utcnow():
    return datetime.now(timezone.utc)


def new_uuid():
    return str(uuid.uuid4())


class User(Base):
    """User account model."""
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=new_uuid)
    username = Column(String(50), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    display_name = Column(String(100), nullable=True)
    avatar_url = Column(String(500), nullable=True)
    status = Column(String(20), default="offline")  # online, offline, away
    created_at = Column(DateTime(timezone=True), default=utcnow)

    # Relationships
    memberships = relationship("Membership", back_populates="user", cascade="all, delete-orphan")
    sent_messages = relationship("Message", back_populates="sender", cascade="all, delete-orphan")
    created_channels = relationship("Channel", back_populates="creator")

    def to_dict(self):
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "display_name": self.display_name or self.username,
            "avatar_url": self.avatar_url,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Channel(Base):
    """Channel model (supports both group channels and DMs)."""
    __tablename__ = "channels"

    id = Column(String(36), primary_key=True, default=new_uuid)
    name = Column(String(100), nullable=False, index=True)
    description = Column(Text, nullable=True)
    is_dm = Column(Boolean, default=False, index=True)
    created_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    # Relationships
    creator = relationship("User", back_populates="created_channels")
    memberships = relationship("Membership", back_populates="channel", cascade="all, delete-orphan")
    messages = relationship("Message", back_populates="channel", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "is_dm": self.is_dm,
            "created_by": self.created_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Membership(Base):
    """Channel membership (tracks which users belong to which channels)."""
    __tablename__ = "memberships"

    id = Column(String(36), primary_key=True, default=new_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    channel_id = Column(String(36), ForeignKey("channels.id", ondelete="CASCADE"), nullable=False)
    joined_at = Column(DateTime(timezone=True), default=utcnow)
    last_read_at = Column(DateTime(timezone=True), default=utcnow)

    # Relationships
    user = relationship("User", back_populates="memberships")
    channel = relationship("Channel", back_populates="memberships")

    __table_args__ = (
        UniqueConstraint("user_id", "channel_id", name="uq_user_channel"),
        Index("ix_membership_user_channel", "user_id", "channel_id"),
    )


class Message(Base):
    """Chat message model."""
    __tablename__ = "messages"

    id = Column(String(36), primary_key=True, default=new_uuid)
    channel_id = Column(String(36), ForeignKey("channels.id", ondelete="CASCADE"), nullable=False)
    sender_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    content = Column(Text, nullable=False)
    message_type = Column(String(20), default="text")  # text, system, ai, shipment
    msg_metadata = Column("metadata", JSONB, nullable=True)  # Extra data (shipment info, AI context, etc.)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    # Relationships
    sender = relationship("User", back_populates="sent_messages")
    channel = relationship("Channel", back_populates="messages")

    __table_args__ = (
        Index("ix_message_channel_created", "channel_id", "created_at"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "channel_id": self.channel_id,
            "sender_id": self.sender_id,
            "content": self.content,
            "message_type": self.message_type,
            "metadata": self.msg_metadata,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "sender": None,  # Populated when joined
        }


class Shipment(Base):
    """Mock shipment data for logistics context."""
    __tablename__ = "shipments"

    id = Column(String(36), primary_key=True, default=new_uuid)
    tracking_id = Column(String(50), unique=True, nullable=False, index=True)
    origin = Column(String(200), nullable=False)
    destination = Column(String(200), nullable=False)
    status = Column(String(50), nullable=False)  # in_transit, delivered, delayed, customs_hold, pending
    eta = Column(DateTime(timezone=True), nullable=True)
    carrier = Column(String(100), nullable=True)
    weight_kg = Column(String(20), nullable=True)
    items = Column(JSONB, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "tracking_id": self.tracking_id,
            "origin": self.origin,
            "destination": self.destination,
            "status": self.status,
            "eta": self.eta.isoformat() if self.eta else None,
            "carrier": self.carrier,
            "weight_kg": self.weight_kg,
            "items": self.items,
            "notes": self.notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class WebhookConfig(Base):
    """Webhook configuration for external integrations."""
    __tablename__ = "webhook_configs"

    id = Column(String(36), primary_key=True, default=new_uuid)
    url = Column(String(500), nullable=False)
    event_type = Column(String(50), nullable=False, index=True)  # shipment_mention, message_posted
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
