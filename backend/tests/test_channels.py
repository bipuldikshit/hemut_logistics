"""Tests for channel endpoints."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_create_channel(client: AsyncClient, auth_headers):
    """Test creating a new channel."""
    headers, user = auth_headers
    response = await client.post(
        "/api/channels",
        json={"name": "test-channel", "description": "A test channel"},
        headers=headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "test-channel"
    assert data["is_dm"] is False


@pytest.mark.asyncio
async def test_create_duplicate_channel(client: AsyncClient, auth_headers):
    """Test creating a channel with duplicate name fails."""
    headers, user = auth_headers
    await client.post(
        "/api/channels",
        json={"name": "dup-channel"},
        headers=headers,
    )
    response = await client.post(
        "/api/channels",
        json={"name": "dup-channel"},
        headers=headers,
    )
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_list_channels(client: AsyncClient, auth_headers):
    """Test listing joined channels."""
    headers, user = auth_headers
    # Create a channel (auto-joins)
    await client.post(
        "/api/channels",
        json={"name": "list-test"},
        headers=headers,
    )
    response = await client.get("/api/channels", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data) >= 1
    assert any(ch["name"] == "list-test" for ch in data)


@pytest.mark.asyncio
async def test_join_and_leave_channel(client: AsyncClient, auth_headers):
    """Test joining and leaving a channel."""
    headers, user = auth_headers
    # Create channel
    create_resp = await client.post(
        "/api/channels",
        json={"name": "join-test"},
        headers=headers,
    )
    channel_id = create_resp.json()["id"]

    # Leave
    leave_resp = await client.post(
        f"/api/channels/{channel_id}/leave",
        headers=headers,
    )
    assert leave_resp.status_code == 200

    # Rejoin
    join_resp = await client.post(
        f"/api/channels/{channel_id}/join",
        headers=headers,
    )
    assert join_resp.status_code == 200


@pytest.mark.asyncio
async def test_get_channel_details(client: AsyncClient, auth_headers):
    """Test getting channel details with members."""
    headers, user = auth_headers
    create_resp = await client.post(
        "/api/channels",
        json={"name": "detail-test"},
        headers=headers,
    )
    channel_id = create_resp.json()["id"]

    response = await client.get(f"/api/channels/{channel_id}", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "detail-test"
    assert len(data["members"]) == 1  # Creator only
