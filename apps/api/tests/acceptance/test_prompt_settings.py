from httpx import AsyncClient
from sqlalchemy import select

from app.infrastructure.db import SessionFactory
from app.models.tables import PromptConfiguration


async def test_prompt_versions_apply_to_future_jobs_and_reset_copies_default(
    authenticated_client: AsyncClient,
) -> None:
    initial = await authenticated_client.get("/api/v1/settings/opportunity-prompt")
    assert initial.status_code == 200, initial.text
    initial_body = initial.json()
    assert initial_body["version"] == 1
    assert initial_body["active"] is True
    assert initial_body["origin"] == "SYSTEM_SEED"

    updated = await authenticated_client.put(
        "/api/v1/settings/opportunity-prompt",
        json={"content": "Prioritize AI platform opportunities supported by evidence."},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    assert updated.json()["origin"] == "USER_EDIT"

    created = await authenticated_client.post(
        "/api/v1/companies",
        json={"name": "Prompt Snapshot Company", "website": "https://prompt.example"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["enrichmentJob"]["promptVersion"] == 2

    reset = await authenticated_client.post("/api/v1/settings/opportunity-prompt/reset")
    assert reset.status_code == 200, reset.text
    reset_body = reset.json()
    assert reset_body["version"] == 3
    assert reset_body["origin"] == "SYSTEM_RESET_COPY"
    assert reset_body["content"] == initial_body["content"]

    async with SessionFactory() as session:
        history = list(
            await session.scalars(select(PromptConfiguration).order_by(PromptConfiguration.version))
        )
    assert [item.version for item in history] == [1, 2, 3]
    assert [item.is_active for item in history] == [False, False, True]
    assert history[0].content == initial_body["content"]
    assert history[1].content == "Prioritize AI platform opportunities supported by evidence."


async def test_prompt_requires_authentication_and_non_blank_content(
    client: AsyncClient, authenticated_client: AsyncClient
) -> None:
    client.cookies.clear()
    assert (await client.get("/api/v1/settings/opportunity-prompt")).status_code == 401

    await authenticated_client.post(
        "/api/v1/auth/login",
        json={"email": "sales@example.com", "password": "password123"},
    )
    invalid = await authenticated_client.put(
        "/api/v1/settings/opportunity-prompt",
        json={"content": "   "},
    )
    assert invalid.status_code == 422
    assert invalid.headers["content-type"].startswith("application/problem+json")
