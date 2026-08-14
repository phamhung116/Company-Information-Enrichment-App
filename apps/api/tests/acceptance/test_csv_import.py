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

    confirmed = await authenticated_client.post(
        f"/api/v1/imports/{report['id']}/confirm",
        json={"selectedRowNumbers": [4]},
    )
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


async def test_cancelled_preview_creates_no_company(authenticated_client: AsyncClient) -> None:
    preview = await authenticated_client.post(
        "/api/v1/imports/preview",
        files={"file": ("companies.csv", "name,website,linkedin\r\nAcme,,\r\n", "text/csv")},
    )
    import_id = preview.json()["id"]
    cancelled = await authenticated_client.post(f"/api/v1/imports/{import_id}/cancel")
    assert cancelled.status_code == 204
    assert (
        await authenticated_client.post(
            f"/api/v1/imports/{import_id}/confirm",
            json={"selectedRowNumbers": [2]},
        )
    ).status_code == 409
    assert (await authenticated_client.get("/api/v1/companies")).json()["totalItems"] == 0


async def test_confirm_imports_only_selected_valid_rows(
    authenticated_client: AsyncClient,
) -> None:
    preview = await authenticated_client.post(
        "/api/v1/imports/preview",
        files={
            "file": (
                "companies.csv",
                "name,website,linkedin\r\nAlpha,,\r\nBeta,,\r\n,https://invalid.example,\r\n",
                "text/csv",
            )
        },
    )
    assert preview.status_code == 201
    report = preview.json()

    confirmed = await authenticated_client.post(
        f"/api/v1/imports/{report['id']}/confirm",
        json={"selectedRowNumbers": [3]},
    )

    assert confirmed.status_code == 200
    assert confirmed.json()["importedCount"] == 1
    companies = (await authenticated_client.get("/api/v1/companies?pageSize=100")).json()
    assert [item["canonicalFields"]["name"] for item in companies["items"]] == ["Beta"]


async def test_confirm_rejects_invalid_or_duplicate_row_selection(
    authenticated_client: AsyncClient,
) -> None:
    preview = await authenticated_client.post(
        "/api/v1/imports/preview",
        files={
            "file": (
                "companies.csv",
                "name,website,linkedin\r\nAlpha,,\r\n,https://invalid.example,\r\n",
                "text/csv",
            )
        },
    )
    import_id = preview.json()["id"]

    rejected = await authenticated_client.post(
        f"/api/v1/imports/{import_id}/confirm",
        json={"selectedRowNumbers": [3]},
    )

    assert rejected.status_code == 422
    assert rejected.json()["code"] == "IMPORT_ROWS_NOT_SELECTABLE"
