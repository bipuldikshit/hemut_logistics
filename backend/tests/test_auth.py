"""Tests for authentication endpoints."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_register_success(client: AsyncClient):
    """Test successful user registration."""
    response = await client.post("/api/auth/register", json={
        "username": "newuser",
        "email": "new@example.com",
        "password": "securepass123",
        "display_name": "New User",
    })
    assert response.status_code == 201
    data = response.json()
    assert "token" in data
    assert data["user"]["username"] == "newuser"
    assert data["user"]["email"] == "new@example.com"


@pytest.mark.asyncio
async def test_register_duplicate_username(client: AsyncClient):
    """Test registration with existing username fails."""
    # Register first user
    await client.post("/api/auth/register", json={
        "username": "duplicate",
        "email": "first@example.com",
        "password": "password123",
    })
    # Try to register with same username
    response = await client.post("/api/auth/register", json={
        "username": "duplicate",
        "email": "second@example.com",
        "password": "password123",
    })
    assert response.status_code == 409
    assert "already taken" in response.json()["detail"]


@pytest.mark.asyncio
async def test_register_invalid_email(client: AsyncClient):
    """Test registration with invalid email fails."""
    response = await client.post("/api/auth/register", json={
        "username": "validuser",
        "email": "not-an-email",
        "password": "password123",
    })
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_register_short_password(client: AsyncClient):
    """Test registration with short password fails."""
    response = await client.post("/api/auth/register", json={
        "username": "validuser",
        "email": "valid@example.com",
        "password": "12345",
    })
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_login_success(client: AsyncClient):
    """Test successful login."""
    # Register
    await client.post("/api/auth/register", json={
        "username": "loginuser",
        "email": "login@example.com",
        "password": "mypassword",
    })
    # Login
    response = await client.post("/api/auth/login", json={
        "username": "loginuser",
        "password": "mypassword",
    })
    assert response.status_code == 200
    data = response.json()
    assert "token" in data
    assert data["user"]["username"] == "loginuser"


@pytest.mark.asyncio
async def test_login_wrong_password(client: AsyncClient):
    """Test login with wrong password fails."""
    # Register
    await client.post("/api/auth/register", json={
        "username": "loginuser2",
        "email": "login2@example.com",
        "password": "correctpass",
    })
    # Login with wrong password
    response = await client.post("/api/auth/login", json={
        "username": "loginuser2",
        "password": "wrongpass",
    })
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_login_nonexistent_user(client: AsyncClient):
    """Test login with non-existent user fails."""
    response = await client.post("/api/auth/login", json={
        "username": "ghostuser",
        "password": "password123",
    })
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_me(client: AsyncClient, auth_headers):
    """Test getting current user profile."""
    headers, user = auth_headers
    response = await client.get("/api/auth/me", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["username"] == "testuser"


@pytest.mark.asyncio
async def test_get_me_no_token(client: AsyncClient):
    """Test accessing protected endpoint without token fails."""
    response = await client.get("/api/auth/me")
    assert response.status_code == 403
