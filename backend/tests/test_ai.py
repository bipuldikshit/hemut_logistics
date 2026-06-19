"""Tests for AI features with MOCKED LLM responses.

These tests verify the AI summarization and Q&A features work end-to-end
without making actual API calls (deterministic, not billable).
"""

import pytest
from httpx import AsyncClient
from unittest.mock import patch, AsyncMock
from datetime import datetime, timezone, timedelta

from app.services.ai_service import set_mock_mode, summarize_channel, ask_question


@pytest.mark.asyncio
async def test_summarize_with_mock(client: AsyncClient, auth_headers):
    """Test thread summarization with mocked LLM response."""
    headers, user = auth_headers

    # Create channel and add messages
    create_resp = await client.post(
        "/api/channels",
        json={"name": "ai-summary-test", "description": "Test channel for AI"},
        headers=headers,
    )
    channel_id = create_resp.json()["id"]

    # Add some messages
    messages = [
        "HMT-2024-001 is in transit from Newark to Boston. ETA 3 PM.",
        "HMT-2024-003 is delayed due to weather on I-65.",
        "Warehouse capacity at 82%. Need to clear Bay 7 today.",
        "Customer AutoZone asking about their shipment status.",
        "Driver Mike confirmed HMT-2024-001 passed the toll plaza.",
    ]
    for msg in messages:
        await client.post(
            f"/api/channels/{channel_id}/messages",
            json={"content": msg},
            headers=headers,
        )

    # Enable mock mode
    set_mock_mode(True)

    try:
        # Call summarize endpoint
        response = await client.post(
            f"/api/ai/summarize/{channel_id}",
            json={"hours": 24},
            headers=headers,
        )
        assert response.status_code == 200
        data = response.json()

        # Verify response structure
        assert "summary" in data
        assert "message_count" in data
        assert "sources" in data
        assert data["message_count"] == 5
        assert len(data["sources"]) > 0
        assert "Shipment Updates" in data["summary"]
    finally:
        set_mock_mode(False)


@pytest.mark.asyncio
async def test_summarize_empty_channel(client: AsyncClient, auth_headers):
    """Test summarization of empty channel."""
    headers, user = auth_headers

    create_resp = await client.post(
        "/api/channels",
        json={"name": "empty-ai-test"},
        headers=headers,
    )
    channel_id = create_resp.json()["id"]

    set_mock_mode(True)
    try:
        response = await client.post(
            f"/api/ai/summarize/{channel_id}",
            json={"hours": 24},
            headers=headers,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["message_count"] == 0
        assert "No messages" in data["summary"]
    finally:
        set_mock_mode(False)


@pytest.mark.asyncio
async def test_ask_question_with_mock(client: AsyncClient, auth_headers):
    """Test RAG Q&A with mocked LLM response."""
    headers, user = auth_headers

    # Create channel with shipment-related messages
    create_resp = await client.post(
        "/api/channels",
        json={"name": "ai-qa-test"},
        headers=headers,
    )
    channel_id = create_resp.json()["id"]

    await client.post(
        f"/api/channels/{channel_id}/messages",
        json={"content": "HMT-2024-003 ETA updated to 6 PM tomorrow. Delayed due to weather."},
        headers=headers,
    )

    set_mock_mode(True)
    try:
        response = await client.post(
            "/api/ai/ask",
            json={
                "question": "What is the ETA for HMT-2024-003?",
                "channel_id": channel_id,
            },
            headers=headers,
        )
        assert response.status_code == 200
        data = response.json()

        assert "answer" in data
        assert "sources" in data
        assert len(data["answer"]) > 0
    finally:
        set_mock_mode(False)


@pytest.mark.asyncio
async def test_ask_empty_question(client: AsyncClient, auth_headers):
    """Test asking empty question fails."""
    headers, user = auth_headers
    response = await client.post(
        "/api/ai/ask",
        json={"question": ""},
        headers=headers,
    )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_summarize_not_member(client: AsyncClient, auth_headers):
    """Test summarizing a channel you're not a member of fails."""
    headers, user = auth_headers
    response = await client.post(
        "/api/ai/summarize/nonexistent-channel-id",
        json={"hours": 24},
        headers=headers,
    )
    assert response.status_code == 404
