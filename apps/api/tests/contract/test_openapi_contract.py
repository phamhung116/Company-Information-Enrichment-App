from app.main import app


def test_protected_endpoints_document_cookie_auth_and_errors() -> None:
    spec = app.openapi()
    assert spec["components"]["securitySchemes"]["SessionCookie"] == {
        "type": "apiKey",
        "in": "cookie",
        "name": "company_enrichment_session",
    }
    list_operation = spec["paths"]["/api/v1/companies"]["get"]
    assert list_operation["security"] == [{"SessionCookie": []}]
    assert {"200", "401", "422", "500", "503"}.issubset(list_operation["responses"])


def test_public_auth_and_readiness_contracts() -> None:
    spec = app.openapi()
    assert "security" not in spec["paths"]["/api/v1/auth/register"]["post"]
    assert {"201", "409", "422", "500", "503"}.issubset(
        spec["paths"]["/api/v1/auth/register"]["post"]["responses"]
    )
    assert {"200", "500", "503"}.issubset(spec["paths"]["/health/ready"]["get"]["responses"])


def test_manual_update_progress_and_current_data_ai_retry_contracts() -> None:
    spec = app.openapi()
    update_operation = spec["paths"]["/api/v1/companies/{company_id}"]["patch"]
    assert {"200", "401", "404", "409", "422", "500", "503"}.issubset(
        update_operation["responses"]
    )
    retry_operation = spec["paths"]["/api/v1/companies/{company_id}/ai-retries"]["post"]
    assert retry_operation["responses"]["202"]
    detail_schema = spec["components"]["schemas"]["CompanyDetail"]
    assert "enrichmentProgress" in detail_schema["properties"]


def test_selective_source_retry_contract_is_documented() -> None:
    spec = app.openapi()
    operation = spec["paths"]["/api/v1/enrichment-jobs/{job_id}/source-retries"]["post"]
    assert {"202", "401", "404", "409", "422", "500", "503"}.issubset(
        operation["responses"]
    )
    request_schema = spec["components"]["schemas"]["SourceRetryRequest"]
    source_ref = request_schema["properties"]["sources"]["items"]["$ref"]
    source_schema_name = source_ref.rsplit("/", 1)[-1]
    assert set(spec["components"]["schemas"][source_schema_name]["enum"]) == {
        "WEBSITE",
        "LINKEDIN",
        "CAREERS",
        "NEWS",
    }


def test_contact_contract_exposes_ai_approach_audit_link() -> None:
    spec = app.openapi()
    contact = spec["components"]["schemas"]["ContactResponse"]
    assert {"approachHint", "approachAnalysisAttemptId"}.issubset(contact["properties"])
