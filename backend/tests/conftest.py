import uuid

import pytest_asyncio
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest_asyncio.fixture
async def client():
    async with LifespanManager(app, startup_timeout=20, shutdown_timeout=20):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
            yield ac


@pytest_asyncio.fixture
async def auth_client(client: AsyncClient):
    """Registers a fresh isolated test user and returns (client, user_data, csrf_token)."""
    email = f"pytest_{uuid.uuid4().hex[:10]}@medrecapp.com"
    password = "TestPassword123!"
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "first_name": "Test",
            "last_name": "Doctor",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    csrf = data["csrf_token"]
    client.headers.update({"X-CSRF-Token": csrf})
    yield client, data["user"], password, csrf
    # Cleanup test account
    await client.delete("/api/v1/auth/account")
