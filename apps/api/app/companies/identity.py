import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import AppProblem
from app.models.tables import Company

WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class DuplicateMatch:
    company_id: object
    matched_by: str


def normalize_company_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    return WHITESPACE.sub(" ", normalized.strip()).casefold()


def _parse_http_url(value: str, *, field_name: str):
    parsed = urlsplit(value.strip())
    if parsed.scheme.casefold() not in {"http", "https"} or not parsed.hostname:
        raise AppProblem(
            422,
            "INVALID_URL",
            "Validation error",
            f"{field_name} must be an absolute HTTP or HTTPS URL.",
            {"errors": [{"path": field_name, "message": "Invalid absolute HTTP(S) URL"}]},
        )
    if parsed.username or parsed.password:
        raise AppProblem(
            422,
            "INVALID_URL",
            "Validation error",
            f"{field_name} must not contain credentials.",
            {"errors": [{"path": field_name, "message": "URL credentials are not allowed"}]},
        )
    return parsed


def normalize_website_domain(value: str | None) -> str | None:
    if not value or not value.strip():
        return None
    parsed = _parse_http_url(value, field_name="website")
    host = parsed.hostname.encode("idna").decode("ascii").casefold().rstrip(".")
    return host.removeprefix("www.")


def normalize_linkedin_url(value: str | None) -> str | None:
    if not value or not value.strip():
        return None
    parsed = _parse_http_url(value, field_name="linkedin")
    host = parsed.hostname.encode("idna").decode("ascii").casefold().rstrip(".")
    host = host.removeprefix("www.")
    if host != "linkedin.com":
        raise AppProblem(
            422,
            "INVALID_LINKEDIN_URL",
            "Validation error",
            "linkedin must use the linkedin.com host.",
            {"errors": [{"path": "linkedin", "message": "Expected a linkedin.com URL"}]},
        )
    path = "/" + "/".join(segment for segment in parsed.path.split("/") if segment)
    if not path.casefold().startswith("/company/"):
        raise AppProblem(
            422,
            "INVALID_LINKEDIN_URL",
            "Validation error",
            "linkedin must be a LinkedIn company URL.",
            {"errors": [{"path": "linkedin", "message": "Expected /company/{slug}"}]},
        )
    return urlunsplit(("https", host, path.casefold(), "", ""))


async def find_duplicate(
    session: AsyncSession,
    *,
    normalized_website_domain: str | None,
    normalized_linkedin_url: str | None,
    normalized_name: str,
    exclude_company_id: object | None = None,
) -> DuplicateMatch | None:
    checks = (
        (Company.normalized_website_domain, normalized_website_domain, "websiteDomain"),
        (Company.normalized_linkedin_url, normalized_linkedin_url, "linkedinUrl"),
        (Company.normalized_name, normalized_name, "companyName"),
    )
    for column, value, label in checks:
        if value is None:
            continue
        statement = select(Company.id).where(column == value)
        if exclude_company_id is not None:
            statement = statement.where(Company.id != exclude_company_id)
        company_id = await session.scalar(statement.limit(1))
        if company_id is not None:
            return DuplicateMatch(company_id=company_id, matched_by=label)
    return None
