"""Message request/response schemas."""

from pydantic import BaseModel, field_validator


class SendMessageRequest(BaseModel):
    content: str
    message_type: str = "text"
    metadata: dict | None = None

    @field_validator("content")
    @classmethod
    def validate_content(cls, v):
        if not v or not v.strip():
            raise ValueError("Message content cannot be empty")
        if len(v) > 5000:
            raise ValueError("Message content must be at most 5000 characters")
        return v


class MessageResponse(BaseModel):
    id: str
    channel_id: str
    sender_id: str
    content: str
    message_type: str
    metadata: dict | None
    created_at: str | None
    sender: dict | None = None


class MessageListResponse(BaseModel):
    messages: list[MessageResponse]
    has_more: bool
    next_cursor: str | None = None
