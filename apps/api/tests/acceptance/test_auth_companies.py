from httpx import AsyncClient
from sqlalchemy import update

from app.infrastructure.db import SessionFactory
from app.models.enums import EnrichmentStatus
from app.models.tables import Company, EnrichmentJob


async def test_registration_session_logout_and_protection(client: AsyncClient) -> None:
    unauthenticated = await client.get("/api/v1/companies")
    assert unauthenticated.status_code == 401
    assert unauthenticated.headers["content-type"].startswith("application/problem+json")

    registered = await client.post(
        "/api/v1/auth/register",
        json={"email": "User@Example.com", "password": "password123"},
    )
    assert registered.status_code == 201
    assert registered.json()["email"] == "user@example.com"
    assert client.cookies.get("company_enrichment_session")

    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200

    logout = await client.post("/api/v1/auth/logout")
    assert logout.status_code == 204
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_create_list_detail_and_duplicate_conflict(
    authenticated_client: AsyncClient,
) -> None:
    created = await authenticated_client.post(
        "/api/v1/companies",
        json={
            "name": "Acme Labs",
            "website": "https://www.acme.example/path",
            "linkedin": "https://linkedin.com/company/acme-labs/",
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    company_id = body["company"]["id"]
    assert body["company"]["enrichmentStatus"] == "PENDING"
    assert body["enrichmentJob"]["status"] == "PENDING"
    assert body["enrichmentJob"]["promptVersion"] == 1

    listed = await authenticated_client.get("/api/v1/companies")
    assert listed.status_code == 200
    assert listed.json()["totalItems"] == 1

    detail = await authenticated_client.get(f"/api/v1/companies/{company_id}")
    assert detail.status_code == 200
    assert detail.json()["canonicalFields"]["name"] == "Acme Labs"
    assert detail.json()["additionalFields"] == {}

    duplicate = await authenticated_client.post(
        "/api/v1/companies",
        json={"name": "Different Name", "website": "http://acme.example/other"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["existingCompanyId"] == company_id
    assert duplicate.json()["duplicateMatchedBy"] == "websiteDomain"


async def test_bulk_delete_companies_and_their_enrichment_history(
    authenticated_client: AsyncClient,
) -> None:
    company_ids: list[str] = []
    for name in ("Delete Alpha", "Delete Beta"):
        created = await authenticated_client.post(
            "/api/v1/companies",
            json={"name": name, "website": f"https://{name.lower().replace(' ', '-')}.example"},
        )
        assert created.status_code == 201
        company_ids.append(created.json()["company"]["id"])

    async with SessionFactory() as session:
        await session.execute(
            update(EnrichmentJob)
            .where(EnrichmentJob.company_id.in_(company_ids))
            .values(status=EnrichmentStatus.FAILED)
        )
        await session.execute(
            update(Company)
            .where(Company.id.in_(company_ids))
            .values(enrichment_status=EnrichmentStatus.FAILED)
        )
        await session.commit()

    deleted = await authenticated_client.request(
        "DELETE", "/api/v1/companies", json={"companyIds": company_ids}
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {
        "deletedCount": 2,
        "deletedCompanyIds": company_ids,
    }

    listed = await authenticated_client.get("/api/v1/companies")
    assert listed.json()["totalItems"] == 0
    for company_id in company_ids:
        detail = await authenticated_client.get(f"/api/v1/companies/{company_id}")
        assert detail.status_code == 404


async def test_bulk_delete_is_atomic_and_rejects_active_enrichment(
    authenticated_client: AsyncClient,
) -> None:
    created = await authenticated_client.post(
        "/api/v1/companies",
        json={"name": "Active Company", "website": "https://active.example"},
    )
    company_id = created.json()["company"]["id"]

    deleted = await authenticated_client.request(
        "DELETE", "/api/v1/companies", json={"companyIds": [company_id]}
    )
    assert deleted.status_code == 409
    assert deleted.json()["code"] == "COMPANY_ENRICHMENT_ACTIVE"
    assert deleted.json()["activeCompanyIds"] == [company_id]
    assert (await authenticated_client.get(f"/api/v1/companies/{company_id}")).status_code == 200
