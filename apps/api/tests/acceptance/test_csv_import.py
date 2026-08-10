from httpx import AsyncClient


async def test_preview_confirm_and_additional_field_round_trip(
    authenticated_client: AsyncClient,
) -> None:
    existing = await authenticated_client.post(
        "/api/v1/companies",
        json={"name": "Existing", "website": "https://existing.example"},
    )
    assert existing.status_code == 201

    csv_content = (
        "name,website,linkedin,apolloLists;,futureColumn,budgetSignal\r\n"
        "Existing,http://www.existing.example/path,,List X,duplicate,HIGH\r\n"
        ",https://invalid.example,,List Y,invalid,LOW\r\n"
        "Imported,https://imported.example,,List Z,future-value,UNKNOWN\r\n"
    )
    preview = await authenticated_client.post(
        "/api/v1/imports/preview",
        files={"file": ("companies.csv", csv_content, "text/csv")},
    )
    assert preview.status_code == 201, preview.text
    report = preview.json()
    assert report["validCount"] == 1
    assert report["invalidCount"] == 1
    assert report["duplicateCount"] == 1
    assert report["importedCount"] == 0

    confirmed = await authenticated_client.post(f"/api/v1/imports/{report['id']}/confirm")
    assert confirmed.status_code == 200
    assert confirmed.json()["importedCount"] == 1

    companies = (await authenticated_client.get("/api/v1/companies?pageSize=100")).json()
    imported = next(
        item for item in companies["items"] if item["canonicalFields"]["name"] == "Imported"
    )
    assert imported["enrichmentStatus"] == "PENDING"
    assert imported["canonicalFields"]["budgetSignal"] == "UNKNOWN"
    assert imported["canonicalFields"]["budgetSignalOrigin"] == "IMPORTED"

    detail = (await authenticated_client.get(f"/api/v1/companies/{imported['id']}")).json()
    assert detail["additionalFields"] == {
        "apolloLists": "List Z",
        "futureColumn": "future-value",
    }

    started = await authenticated_client.post(
        f"/api/v1/companies/{imported['id']}/enrichment"
    )
    assert started.status_code == 202, started.text
    assert started.json()["jobType"] == "INITIAL"
    assert started.json()["status"] == "PENDING"
    refreshed = await authenticated_client.get(f"/api/v1/companies/{imported['id']}")
    assert refreshed.json()["enrichmentStatus"] == "ENRICHING"
    assert (
        await authenticated_client.post(f"/api/v1/companies/{imported['id']}/enrichment")
    ).status_code == 409


async def test_cancelled_preview_creates_no_company(authenticated_client: AsyncClient) -> None:
    preview = await authenticated_client.post(
        "/api/v1/imports/preview",
        files={"file": ("companies.csv", "name,website,linkedin\r\nAcme,,\r\n", "text/csv")},
    )
    import_id = preview.json()["id"]
    cancelled = await authenticated_client.post(f"/api/v1/imports/{import_id}/cancel")
    assert cancelled.status_code == 204
    assert (
        await authenticated_client.post(f"/api/v1/imports/{import_id}/confirm")
    ).status_code == 409
    assert (await authenticated_client.get("/api/v1/companies")).json()["totalItems"] == 0
