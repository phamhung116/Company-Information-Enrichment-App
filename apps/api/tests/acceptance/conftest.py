import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.infrastructure.db import SessionFactory
from app.main import app


@pytest_asyncio.fixture(autouse=True)
async def clean_database():
    async with SessionFactory() as session:
        await session.execute(
            text(
                "TRUNCATE TABLE users, companies, prompt_configurations, imports "
                "RESTART IDENTITY CASCADE"
            )
        )
        await session.commit()
    yield


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as test_client:
        yield test_client


@pytest_asyncio.fixture
async def authenticated_client(client: AsyncClient) -> AsyncClient:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "sales@example.com", "password": "password123"},
    )
    assert response.status_code == 201
    return client
