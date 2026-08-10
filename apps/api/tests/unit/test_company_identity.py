import pytest

from app.api.errors import AppProblem
from app.companies.identity import (
    normalize_company_name,
    normalize_linkedin_url,
    normalize_website_domain,
)


def test_company_identity_normalization() -> None:
    assert normalize_company_name("  Acme   Labs  ") == "acme labs"
    assert normalize_website_domain("https://www.Example.com/path?q=1#x") == "example.com"
    assert (
        normalize_linkedin_url("http://www.linkedin.com/company/Acme/?trk=test")
        == "https://linkedin.com/company/acme"
    )


def test_linkedin_requires_company_url() -> None:
    with pytest.raises(AppProblem) as caught:
        normalize_linkedin_url("https://linkedin.com/in/someone")
    assert caught.value.code == "INVALID_LINKEDIN_URL"
