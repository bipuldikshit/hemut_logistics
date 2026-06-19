"""Channel request/response schemas."""

from pydantic import BaseModel, field_validator


class CreateChannelRequest(BaseModel):
    name: str
    description: str | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v):
        if len(v) < 2:
            raise ValueError("Channel name must be at least 2 characters")
        if len(v) > 100:
            raise ValueError("Channel name must be at most 100 characters")
        return v.lower().replace(" ", "-")


class CreateDMRequest(BaseModel):
    user_id: str


class ChannelResponse(BaseModel):
    id: str
    name: str
    description: str | None
    is_dm: bool
    created_by: str | None
    created_at: str | None
    unread_count: int = 0
    members: list[dict] | None = None
    member_count: int = 0
