import ipaddress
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
    cleaned = value.strip()
    parsed = urlsplit(cleaned)
    if parsed.scheme.casefold() not in {"http", "https"} or not parsed.hostname:
        raise AppProblem(
            422,
            "INVALID_URL",
            "Dữ liệu không hợp lệ",
            f"{field_name} phải là URL HTTP hoặc HTTPS đầy đủ.",
            {"errors": [{"path": field_name, "message": "URL HTTP(S) đầy đủ không hợp lệ"}]},
        )
    if parsed.username or parsed.password:
        raise AppProblem(
            422,
            "INVALID_URL",
            "Dữ liệu không hợp lệ",
            f"{field_name} không được chứa tài khoản hoặc mật khẩu.",
            {"errors": [{"path": field_name, "message": "URL không được chứa credentials"}]},
        )
    if any(character.isspace() for character in cleaned):
        raise AppProblem(
            422,
            "INVALID_URL",
            "Dữ liệu không hợp lệ",
            f"{field_name} không được chứa khoảng trắng.",
            {"errors": [{"path": field_name, "message": "URL chứa khoảng trắng"}]},
        )
    try:
        _ = parsed.port
    except ValueError as exc:
        raise AppProblem(
            422,
            "INVALID_URL",
            "Dữ liệu không hợp lệ",
            f"{field_name} chứa cổng mạng không hợp lệ.",
            {"errors": [{"path": field_name, "message": "Cổng mạng không hợp lệ"}]},
        ) from exc
    _validate_public_hostname(parsed.hostname, field_name=field_name)
    return parsed


def _validate_public_hostname(hostname: str, *, field_name: str) -> None:
    try:
        host = hostname.encode("idna").decode("ascii").casefold().rstrip(".")
    except UnicodeError as exc:
        raise _invalid_hostname(field_name) from exc
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        labels = host.split(".")
        if re.fullmatch(r"[0-9.]+", host) or len(labels) < 2 or any(
            not label
            or len(label) > 63
            or label.startswith("-")
            or label.endswith("-")
            or re.fullmatch(r"[a-z0-9-]+", label) is None
            for label in labels
        ):
            raise _invalid_hostname(field_name) from None
    else:
        if not address.is_global:
            raise _invalid_hostname(field_name)


def _invalid_hostname(field_name: str) -> AppProblem:
    return AppProblem(
        422,
        "INVALID_URL_HOST",
        "Dữ liệu không hợp lệ",
        f"{field_name} phải sử dụng hostname công khai hợp lệ.",
        {"errors": [{"path": field_name, "message": "Hostname công khai không hợp lệ"}]},
    )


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
    if host not in {"linkedin.com", "www.linkedin.com"}:
        raise AppProblem(
            422,
            "INVALID_LINKEDIN_URL",
            "Dữ liệu không hợp lệ",
            "LinkedIn phải sử dụng host linkedin.com hoặc www.linkedin.com.",
            {
                "errors": [
                    {
                        "path": "linkedin",
                        "message": "Cần URL thuộc linkedin.com hoặc www.linkedin.com",
                    }
                ]
            },
        )
    segments = [segment for segment in parsed.path.split("/") if segment]
    if len(segments) < 2 or segments[0].casefold() != "company" or not segments[1].strip():
        raise AppProblem(
            422,
            "INVALID_LINKEDIN_URL",
            "Dữ liệu không hợp lệ",
            "LinkedIn phải là URL trang công ty có dạng /company/{slug}.",
            {"errors": [{"path": "linkedin", "message": "Cần đường dẫn /company/{slug}"}]},
        )
    path = f"/company/{segments[1].casefold()}"
    return urlunsplit(("https", "linkedin.com", path, "", ""))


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
