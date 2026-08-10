from httpx import AsyncClient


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
