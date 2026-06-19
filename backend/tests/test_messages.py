"""Tests for message endpoints."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_send_message(client: AsyncClient, auth_headers):
    """Test sending a message to a channel."""
    headers, user = auth_headers
    # Create channel
    create_resp = await client.post(
        "/api/channels",
        json={"name": "msg-test"},
        headers=headers,
    )
    channel_id = create_resp.json()["id"]

    # Send message
    response = await client.post(
        f"/api/channels/{channel_id}/messages",
        json={"content": "Hello logistics team!"},
        headers=headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["content"] == "Hello logistics team!"
    assert data["sender"]["username"] == "testuser"


@pytest.mark.asyncio
async def test_get_messages_pagination(client: AsyncClient, auth_headers):
    """Test fetching messages with pagination."""
    headers, user = auth_headers
    # Create channel
    create_resp = await client.post(
        "/api/channels",
        json={"name": "pagination-test"},
        headers=headers,
    )
    channel_id = create_resp.json()["id"]

    # Send multiple messages
    for i in range(5):
        await client.post(
            f"/api/channels/{channel_id}/messages",
            json={"content": f"Message {i}"},
            headers=headers,
        )

    # Fetch messages
    response = await client.get(
        f"/api/channels/{channel_id}/messages?limit=3",
        headers=headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["messages"]) == 3
    assert data["has_more"] is True


@pytest.mark.asyncio
async def test_send_empty_message(client: AsyncClient, auth_headers):
    """Test sending empty message fails."""
    headers, user = auth_headers
    create_resp = await client.post(
        "/api/channels",
        json={"name": "empty-msg-test"},
        headers=headers,
    )
    channel_id = create_resp.json()["id"]

    response = await client.post(
        f"/api/channels/{channel_id}/messages",
        json={"content": ""},
        headers=headers,
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_message_not_member(client: AsyncClient, auth_headers):
    """Test sending message to channel you're not a member of fails."""
    headers, user = auth_headers
    response = await client.post(
        "/api/channels/nonexistent-id/messages",
        json={"content": "Should fail"},
        headers=headers,
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_mark_as_read(client: AsyncClient, auth_headers):
    """Test marking a channel as read."""
    headers, user = auth_headers
    create_resp = await client.post(
        "/api/channels",
        json={"name": "read-test"},
        headers=headers,
    )
    channel_id = create_resp.json()["id"]

    response = await client.post(
        f"/api/channels/{channel_id}/read",
        headers=headers,
    )
    assert response.status_code == 200
