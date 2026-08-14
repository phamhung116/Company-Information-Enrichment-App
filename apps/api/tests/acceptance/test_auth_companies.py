import uuid

from httpx import AsyncClient
from sqlalchemy import select, update

from app.infrastructure.db import SessionFactory
from app.models.enums import DataOrigin, EnrichmentStatus
from app.models.tables import Company, EnrichmentJob, FieldProvenance


async def test_registration_session_logout_and_protection(client: AsyncClient) -> None:
    unauthenticated = await client.get("/api/v1/companies")
    assert unauthenticated.status_code == 401
    assert unauthenticated.headers["content-type"].startswith("application/problem+json")

    registered = await client.post(
        "/api/v1/auth/register",
        json={"email": "User@HiLab.asia", "password": "password123"},
    )
    assert registered.status_code == 201
    assert registered.json()["email"] == "user@hilab.asia"
    assert client.cookies.get("company_enrichment_session")

    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200

    logout = await client.post("/api/v1/auth/logout")
    assert logout.status_code == 204
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_registration_and_login_reject_non_hilab_email(client: AsyncClient) -> None:
    for path in ("register", "login"):
        response = await client.post(
            f"/api/v1/auth/{path}",
            json={"email": "user@example.com", "password": "password123"},
        )
        assert response.status_code == 422
        assert response.headers["content-type"].startswith("application/problem+json")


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
    assert detail.json()["sourceTargets"] == {
        "website": "https://www.acme.example/path",
        "linkedin": "https://linkedin.com/company/acme-labs/",
        "careers": "https://www.acme.example/careers",
        "news": "https://news.google.com/search?q=Acme+Labs",
    }
    assert detail.json()["enrichmentProgress"] == {
        "jobId": body["enrichmentJob"]["id"],
        "jobType": "INITIAL",
        "jobStatus": "PENDING",
        "parentJobId": None,
        "selectedRetrySources": [],
        "analysisStatus": None,
        "analysisTrigger": None,
    }

    duplicate = await authenticated_client.post(
        "/api/v1/companies",
        json={"name": "Different Name", "website": "http://acme.example/other"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["existingCompanyId"] == company_id
    assert duplicate.json()["duplicateMatchedBy"] == "websiteDomain"


async def test_manual_company_field_update_validates_and_records_provenance(
    authenticated_client: AsyncClient,
) -> None:
    created = await authenticated_client.post(
        "/api/v1/companies",
        json={"name": "Editable Labs", "website": "https://editable.example"},
    )
    company_id = created.json()["company"]["id"]

    updated = await authenticated_client.patch(
        f"/api/v1/companies/{company_id}",
        json={
            "industry": "Enterprise software",
            "employeeCount": 120,
            "keywords": ["AI", "automation"],
            "city": "Singapore",
            "facebook": "https://facebook.com/editable-labs",
        },
    )
    assert updated.status_code == 200, updated.text
    fields = updated.json()["canonicalFields"]
    assert fields["industry"] == "Enterprise software"
    assert fields["employeeCount"] == 120
    assert fields["keywords"] == ["AI", "automation"]
    assert fields["facebook"] == "https://facebook.com/editable-labs"
    assert updated.json()["manuallyEdited"] is True

    async with SessionFactory() as session:
        rows = list(
            (
                await session.scalars(
                    select(FieldProvenance).where(
                        FieldProvenance.company_id == uuid.UUID(company_id),
                        FieldProvenance.origin == DataOrigin.MANUAL,
                    )
                )
            ).all()
        )
    assert {row.field_name for row in rows} == {
        "industry",
        "employeeCount",
        "keywords",
        "city",
        "facebook",
    }

    invalid = await authenticated_client.patch(
        f"/api/v1/companies/{company_id}", json={"employeeCount": -1}
    )
    assert invalid.status_code == 422


async def test_manual_source_target_update_round_trips_and_records_provenance(
    authenticated_client: AsyncClient,
) -> None:
    created = await authenticated_client.post(
        "/api/v1/companies",
        json={"name": "Source Target Labs", "website": "https://source.example"},
    )
    company_id = created.json()["company"]["id"]

    updated = await authenticated_client.patch(
        f"/api/v1/companies/{company_id}",
        json={
            "sourceTargets": {
                "careers": "https://jobs.source.example/openings",
                "news": "https://news.example/source-target-labs",
            }
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["sourceTargets"]["careers"] == (
        "https://jobs.source.example/openings"
    )
    assert updated.json()["sourceTargets"]["news"] == (
        "https://news.example/source-target-labs"
    )

    async with SessionFactory() as session:
        rows = list(
            (
                await session.scalars(
                    select(FieldProvenance).where(
                        FieldProvenance.company_id == uuid.UUID(company_id),
                        FieldProvenance.origin == DataOrigin.MANUAL,
                    )
                )
            ).all()
        )
    assert {row.field_name for row in rows} == {
        "sourceTargets.careers",
        "sourceTargets.news",
    }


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
