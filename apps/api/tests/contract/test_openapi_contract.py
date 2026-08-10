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
