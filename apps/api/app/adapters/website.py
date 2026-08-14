"""SSRF-safe website crawling adapter using httpx + BeautifulSoup.

Extracts meta tags, title, and Open Graph fields from a company website.
Enforces SSRF safety: rejects loopback, link-local, private-network, and
credential-bearing URLs, and validates each redirect target.

See: specs/001-company-enrichment-mvp/contracts/source-adapters.md §Website
"""

import ipaddress
import json
import logging
import socket
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from html import unescape
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
import markdownify
from bs4 import BeautifulSoup

from app.adapters.protocols import (
    FailureCode,
    SourceRequest,
    SourceResult,
    failed_result,
    skipped_result,
    succeeded_result,
)
from app.enrichment.normalize import normalize_crawl_payload
from app.infrastructure.settings import get_settings
from app.models.enums import SourceType

logger = logging.getLogger("company_enrichment.adapters.website")

_SOURCE_TYPE = SourceType.WEBSITE
_MAX_REDIRECTS = 5
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MB — enough for any HTML page
_DEFAULT_TIMEOUT_SECONDS = 20.0
_USER_AGENT = "CompanyEnrichmentBot/1.0 (+https://hilab.vn/bot)"
_PAGE_PATH_HINTS = (
    "about",
    "company",
    "contact",
    "careers",
    "jobs",
    "team",
    "products",
    "solutions",
    "blog",
    "news",
    "press",
    "hiring",
    "open-roles",
    "investor",
    "investors",
    "financial",
    "finance",
    "ir",
)
_FINANCIAL_HOST_HINTS = (
    "finance",
    "financial",
    "financials",
    "investor",
    "investors",
    "ir",
)
_IGNORED_PATH_HINTS = (
    "privacy",
    "terms",
    "cookie",
    "login",
    "signin",
    "signup",
    "subscribe",
    "help",
    "support",
    "faq",
    "legal",
)
_MAX_SITEMAP_PAGES = 6
_MAX_INTERNAL_PAGES = 2
_MAX_FINANCIAL_DISCOVERY_PAGES = 3
_PAGE_PRIORITY_RULES: tuple[tuple[str, int], ...] = (
    ("home", 100),
    ("about", 140),
    ("company", 130),
    ("who-we-are", 120),
    ("contact", 125),
    ("careers", 150),
    ("jobs", 150),
    ("hiring", 145),
    ("open-roles", 145),
    ("solutions", 110),
    ("service", 105),
    ("product", 105),
    ("blog", 95),
    ("news", 95),
    ("press", 95),
    ("resources", 80),
    ("locations", 85),
    ("team", 75),
    ("leadership", 75),
    ("investor", 160),
    ("investors", 160),
    ("financial", 160),
    ("finance", 160),
)
_JS_HEAVY_MARKERS = ("__NEXT_DATA__", "__NUXT__", "data-reactroot", "window.__INITIAL_STATE__")
_TECH_KEYWORDS = (
    "python",
    "django",
    "fastapi",
    "flask",
    "node",
    "node.js",
    "react",
    "next.js",
    "vue",
    "angular",
    "typescript",
    "postgresql",
    "mysql",
    "redis",
    "kubernetes",
    "aws",
    "gcp",
    "azure",
    "docker",
    "terraform",
    "automation",
)
_HIRING_SIGNAL_PHRASES = (
    "we're hiring",
    "we are hiring",
    "we're looking for",
    "join our team",
    "open roles",
    "open positions",
    "careers",
    "jobs",
    "tuyển dụng",
    "cơ hội việc làm",
    "vị trí đang mở",
    "gia nhập đội ngũ",
)
_GROWTH_SIGNAL_PHRASES = (
    "raised",
    "series a",
    "series b",
    "funding",
    "mở rộng",
    "khai trương",
)
_ABOUT_PAGE_KEYWORDS = ("about", "company", "who we are", "our story", "mission", "vision")
_CAREERS_PAGE_KEYWORDS = ("careers", "jobs", "open roles", "open positions", "join our team")
_TEXT_SAMPLE_LIMIT = 4000

# Private / reserved IP ranges (RFC 1918, RFC 3927, loopback, etc.)
_PRIVATE_NETWORKS = [
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),  # link-local
    ipaddress.ip_network("127.0.0.0/8"),  # loopback IPv4
    ipaddress.ip_network("::1/128"),  # loopback IPv6
    ipaddress.ip_network("fc00::/7"),  # ULA (IPv6 private)
    ipaddress.ip_network("fe80::/10"),  # link-local IPv6
    ipaddress.ip_network("0.0.0.0/8"),  # unspecified
    ipaddress.ip_network("100.64.0.0/10"),  # carrier-grade NAT
    ipaddress.ip_network("192.0.2.0/24"),  # TEST-NET-1
    ipaddress.ip_network("198.51.100.0/24"),  # TEST-NET-2
    ipaddress.ip_network("203.0.113.0/24"),  # TEST-NET-3
    ipaddress.ip_network("240.0.0.0/4"),  # reserved
    ipaddress.ip_network("255.255.255.255/32"),  # broadcast
]


# ---------------------------------------------------------------------------
# SSRF safety
# ---------------------------------------------------------------------------


class SsrfError(Exception):
    """Raised when a URL fails SSRF safety validation."""

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


def _validate_url_ssrf(url: str) -> None:
    """Validate a URL against SSRF safety rules.

    Raises SsrfError if the URL is considered unsafe.
    Rules enforced:
    - Only http / https schemes allowed.
    - No credentials (username or password) in the URL.
    - Hostname must resolve to a public, non-reserved IP address.
    - Hostname "localhost" is rejected by name.
    """
    try:
        parsed = urlsplit(url)
    except Exception as exc:
        raise SsrfError(f"URL could not be parsed: {exc}") from exc

    scheme = (parsed.scheme or "").casefold()
    if scheme not in {"http", "https"}:
        raise SsrfError(f"Scheme '{scheme}' is not allowed; only http/https are permitted.")

    if parsed.username or parsed.password:
        raise SsrfError("URL must not contain credentials.")

    hostname = parsed.hostname or ""
    if not hostname:
        raise SsrfError("URL has no hostname.")

    if hostname.casefold() == "localhost":
        raise SsrfError("'localhost' is not a permitted target.")

    # Resolve hostname to IP addresses and check each one.
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise SsrfError(f"Hostname '{hostname}' could not be resolved: {exc}") from exc

    for _family, _type, _proto, _canonname, sockaddr in infos:
        ip_str = sockaddr[0]
        try:
            addr = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        for network in _PRIVATE_NETWORKS:
            if addr in network:
                raise SsrfError(f"Hostname '{hostname}' resolves to reserved address {ip_str}.")


# ---------------------------------------------------------------------------
# HTML extraction helpers
# ---------------------------------------------------------------------------


def _extract_fields(soup: BeautifulSoup, *, source_url: str) -> dict[str, Any]:
    """Extract candidate company fields from parsed HTML."""
    candidate: dict[str, Any] = {}
    meta_description: str | None = None
    og_description: str | None = None

    # Title
    title_tag = soup.find("title")
    if title_tag and title_tag.string:
        candidate["name"] = title_tag.string.strip()

    # Open Graph site name (preferred over title for company name)
    og_site_name = soup.find("meta", property="og:site_name")
    if og_site_name and og_site_name.get("content"):
        candidate["name"] = str(og_site_name["content"]).strip()

    # Meta description
    meta_desc = soup.find("meta", attrs={"name": "description"})
    if meta_desc and meta_desc.get("content"):
        meta_description = str(meta_desc["content"]).strip()
        candidate["description"] = meta_description

    # Open Graph description (overrides meta description if present)
    og_desc = soup.find("meta", property="og:description")
    if og_desc and og_desc.get("content"):
        og_description = str(og_desc["content"]).strip()
        candidate["description"] = og_description

    json_ld_fields = _extract_json_ld_fields(soup)
    candidate = _merge_field_candidates(json_ld_fields, candidate)

    text_fields = _extract_text_fields(soup, source_url=source_url)
    candidate = _merge_field_candidates(text_fields, candidate)

    # Keywords
    meta_kw = soup.find("meta", attrs={"name": "keywords"})
    if meta_kw and meta_kw.get("content"):
        raw_kw = str(meta_kw["content"])
        candidate["keywords"] = [k.strip() for k in raw_kw.split(",") if k.strip()]

    # Basic tech extraction from script URLs and page text.
    techs = _extract_technologies(soup)
    if techs:
        candidate["technologies"] = techs

    signals = _extract_signals(soup, source_url=source_url)
    if signals:
        candidate.setdefault("signals", [])
        candidate["signals"].extend(signals)

    contact_fields = _extract_contact_fields(soup, source_url=source_url)
    candidate = _merge_field_candidates(candidate, contact_fields)

    if og_description:
        candidate["description"] = og_description
    elif meta_description:
        candidate["description"] = meta_description

    # Always include the validated source URL as the website field.
    candidate["website"] = source_url

    return candidate


def _extract_evidence(soup: BeautifulSoup, *, source_url: str) -> dict[str, Any]:
    """Extract safe evidence (no raw HTML, no credentials)."""
    evidence: dict[str, Any] = {"source_url": source_url}

    title_tag = soup.find("title")
    if title_tag and title_tag.string:
        evidence["title"] = title_tag.string.strip()

    meta_desc = soup.find("meta", attrs={"name": "description"})
    if meta_desc and meta_desc.get("content"):
        evidence["meta_description"] = str(meta_desc["content"]).strip()

    og_site_name = soup.find("meta", property="og:site_name")
    if og_site_name and og_site_name.get("content"):
        evidence["og_site_name"] = str(og_site_name["content"]).strip()

    og_desc = soup.find("meta", property="og:description")
    if og_desc and og_desc.get("content"):
        evidence["og_description"] = str(og_desc["content"]).strip()

    og_type = soup.find("meta", property="og:type")
    if og_type and og_type.get("content"):
        evidence["og_type"] = str(og_type["content"]).strip()

    json_ld_types = []
    for block in soup.find_all("script", attrs={"type": "application/ld+json"}):
        text = block.string or block.get_text(strip=True)
        if text:
            try:
                parsed = json.loads(text)
            except Exception:
                continue
            json_ld_types.extend(_json_ld_type_names(parsed))
    if json_ld_types:
        evidence["json_ld_types"] = list(dict.fromkeys(json_ld_types))

    return evidence


def _extract_json_ld_fields(soup: BeautifulSoup) -> dict[str, Any]:
    """Extract organization-style fields from JSON-LD without inventing values."""
    result: dict[str, Any] = {}
    for block in soup.find_all("script", attrs={"type": "application/ld+json"}):
        text = block.string or block.get_text(strip=True)
        if not text:
            continue
        try:
            parsed = json.loads(text)
        except Exception:
            continue
        for item in _iter_json_ld_items(parsed):
            item_type = " ".join(_json_ld_type_names(item)).casefold()
            if (
                "organization" not in item_type
                and "corporation" not in item_type
                and "company" not in item_type
            ):
                continue
            result = _merge_field_candidates(result, _organization_fields_from_json_ld(item))
    return result


def _iter_json_ld_items(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        items: list[dict[str, Any]] = []
        for entry in value:
            items.extend(_iter_json_ld_items(entry))
        return items
    if isinstance(value, dict):
        if "@graph" in value:
            return _iter_json_ld_items(value["@graph"])
        return [value]
    return []


def _json_ld_type_names(value: Any) -> list[str]:
    names: list[str] = []
    if isinstance(value, list):
        for entry in value:
            names.extend(_json_ld_type_names(entry))
    elif isinstance(value, dict):
        type_value = value.get("@type")
        if isinstance(type_value, str):
            names.append(type_value)
        elif isinstance(type_value, list):
            names.extend([str(entry) for entry in type_value if entry])
    return names


def _organization_fields_from_json_ld(item: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key in ("name", "description", "telephone", "keywords", "industry", "slogan"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            mapped_key = "companyPhone" if key == "telephone" else key
            result[mapped_key] = value.strip()
    same_as = item.get("sameAs")
    if isinstance(same_as, list):
        result["sourceUrls"] = [str(url).strip() for url in same_as if str(url).strip()]
    founding = item.get("foundingDate")
    if isinstance(founding, str) and founding.strip():
        result["foundedYear"] = _extract_year(founding)
    address = item.get("address")
    if isinstance(address, dict):
        mapping = {
            "streetAddress": "street",
            "addressLocality": "city",
            "addressRegion": "state",
            "addressCountry": "country",
            "postalCode": "postcode",
        }
        for source_key, target_key in mapping.items():
            value = address.get(source_key)
            if isinstance(value, str) and value.strip():
                result[target_key] = value.strip()
    logo = item.get("logo")
    if isinstance(logo, str) and logo.strip():
        result.setdefault("additionalFields", {})
        result["additionalFields"]["logo"] = logo.strip()
    return result


def _extract_contact_fields(soup: BeautifulSoup, *, source_url: str) -> dict[str, Any]:
    """Extract contact and social identity fields from visible links and metadata."""
    result: dict[str, Any] = {}
    social_urls: dict[str, str] = {}

    for anchor in soup.find_all("a", href=True):
        href = unescape(str(anchor.get("href")).strip())
        if not href:
            continue
        lowered = href.casefold()
        if lowered.startswith("tel:") and not result.get("company_phone"):
            result["company_phone"] = href[4:].strip()
        elif lowered.startswith("mailto:") and not result.get("email"):
            result["email"] = href[7:].strip()
        elif "linkedin.com/" in lowered and "linkedin" not in social_urls:
            social_urls["linkedin"] = href
        elif "facebook.com/" in lowered and "facebook" not in social_urls:
            social_urls["facebook"] = href
        elif "x.com/" in lowered or "twitter.com/" in lowered:
            social_urls["twitter"] = href
        elif "instagram.com/" in lowered and "instagram" not in social_urls:
            social_urls["instagram"] = href
        elif "youtube.com/" in lowered and "youtube" not in social_urls:
            social_urls["youtube"] = href

    if social_urls:
        result.setdefault("sourceUrls", [])
        for social_url in social_urls.values():
            if social_url not in result["sourceUrls"]:
                result["sourceUrls"].append(social_url)
        if social_urls.get("facebook"):
            result["facebook"] = social_urls["facebook"]
        if social_urls.get("twitter"):
            result["twitter"] = social_urls["twitter"]

    for meta_name, field in (("twitter:site", "twitter"), ("twitter:url", "website")):
        meta = soup.find("meta", attrs={"name": meta_name})
        if meta and meta.get("content") and field not in result:
            result[field] = str(meta["content"]).strip()

    return result


def _extract_year(value: str) -> int | None:
    for token in value.replace("/", "-").split("-"):
        if len(token) == 4 and token.isdigit():
            year = int(token)
            if 1800 <= year <= 2100:
                return year
    return None


def _extract_signals(soup: BeautifulSoup, *, source_url: str) -> list[dict[str, Any]]:
    text = soup.get_text(" ", strip=True)
    lower_text = text.casefold()
    signals = []

    hiring_matched = [phrase for phrase in _HIRING_SIGNAL_PHRASES if phrase in lower_text]
    if hiring_matched:
        detail = ", ".join(dict.fromkeys(hiring_matched))
        summary = (
            f"Website hiring signal on {source_url}:"
            f" detected hiring-related evidence ({detail})."
            f" No specific role could be confirmed from the page text."
        )
        signals.append(
            {
                "type": "HIRING",
                "summary": summary,
                "source_url": source_url,
            }
        )

    growth_matched = [phrase for phrase in _GROWTH_SIGNAL_PHRASES if phrase in lower_text]
    if growth_matched:
        detail = ", ".join(dict.fromkeys(growth_matched))
        summary = (
            f"Website growth signal on {source_url}:"
            f" detected growth or funding evidence ({detail})."
            f" The page does not specify a funding round."
        )
        signals.append(
            {
                "type": "GROWTH",
                "summary": summary,
                "source_url": source_url,
            }
        )

    return signals


def _extract_text_fields(soup: BeautifulSoup, *, source_url: str) -> dict[str, Any]:
    """Derive safe candidate fields from visible text on home/about/careers pages."""
    text_blocks = _collect_visible_text_blocks(soup)
    if not text_blocks:
        return {}

    lower_text = " ".join(text_blocks).casefold()
    candidate: dict[str, Any] = {}

    if "description" not in candidate:
        lead = _first_nonempty(text_blocks[:3])
        if lead:
            candidate["description"] = lead

    keywords = _extract_keywords_from_text(lower_text)
    if keywords:
        candidate["keywords"] = keywords

    technologies = _extract_technologies_from_text(lower_text)
    if technologies:
        candidate["technologies"] = technologies

    # Hiring signals are already extracted globally in _extract_fields now

    return candidate


def _collect_visible_text_blocks(soup: BeautifulSoup) -> list[str]:
    blocks: list[str] = []
    for tag in soup.find_all(["h1", "h2", "h3", "p", "li", "article", "section"]):
        text = " ".join(tag.stripped_strings).strip()
        if not text:
            continue
        text = " ".join(text.split())
        if len(text) < 20:
            continue
        if text not in blocks:
            blocks.append(text)
        if len(" ".join(blocks)) >= _TEXT_SAMPLE_LIMIT:
            break
    return blocks


def _first_nonempty(values: list[str]) -> str | None:
    for value in values:
        cleaned = value.strip()
        if cleaned:
            return cleaned
    return None


def _extract_keywords_from_text(lower_text: str) -> list[str]:
    keywords: list[str] = []
    domain_hints = (
        "ai",
        "data",
        "platform",
        "cloud",
        "engineering",
        "consulting",
        "services",
        "infrastructure",
        "integration",
        "staffing",
        "automation",
        "product",
        "enterprise",
        "digital transformation",
        "managed services",
        "technology",
        "solutions",
    )
    for token in domain_hints:
        if token in lower_text and token not in keywords:
            keywords.append(token)
    return keywords


def _extract_technologies_from_text(lower_text: str) -> list[str]:
    hits: list[str] = []
    for token in _TECH_KEYWORDS:
        if token in lower_text and token not in hits:
            hits.append(token)
    return hits


def _extract_technologies(soup: BeautifulSoup) -> list[str]:
    haystack_parts: list[str] = []
    for script in soup.find_all("script"):
        src = script.get("src")
        if src:
            haystack_parts.append(str(src))
    text = soup.get_text(" ", strip=True)
    haystack_parts.append(text[:20_000])
    haystack = " ".join(haystack_parts).casefold()
    hits = []
    for token in _TECH_KEYWORDS:
        if token in haystack and token not in hits:
            hits.append(token)
    return hits


def _is_js_heavy(soup: BeautifulSoup, raw_html: bytes) -> bool:
    page_text = raw_html.decode(errors="ignore").casefold()
    if any(marker.casefold() in page_text for marker in _JS_HEAVY_MARKERS):
        return True
    scripts = len(soup.find_all("script"))
    body_text = soup.get_text(" ", strip=True)
    return scripts >= 8 and len(body_text) < 800


def _discover_internal_links(soup: BeautifulSoup, *, source_url: str) -> list[str]:
    parsed_source = urlsplit(source_url)
    base_host = parsed_source.hostname or ""
    links: list[str] = []
    for anchor in soup.find_all("a", href=True):
        href = str(anchor.get("href"))
        if not href:
            continue
        absolute = urljoin(source_url, href)
        parsed = urlsplit(absolute)
        if parsed.scheme not in {"http", "https"}:
            continue
        if not _is_same_domain_or_subdomain(parsed.hostname or "", base_host):
            continue
        path = (parsed.path or "").casefold()
        if any(hint in path for hint in _PAGE_PATH_HINTS):
            if absolute not in links:
                links.append(absolute)
        elif anchor_text_matches(anchor):
            if absolute not in links:
                links.append(absolute)
    return links[:4]


def _is_financial_host(hostname: str) -> bool:
    host = hostname.casefold().removeprefix("www.")
    return any(
        host == hint or host.startswith(f"{hint}.") or f".{hint}." in host
        for hint in _FINANCIAL_HOST_HINTS
    )


def anchor_text_matches(anchor: Any) -> bool:
    text = " ".join(anchor.stripped_strings).casefold()
    hints = (*_PAGE_PATH_HINTS, *_ABOUT_PAGE_KEYWORDS, *_CAREERS_PAGE_KEYWORDS)
    return any(hint in text for hint in hints)


def _is_same_domain_or_subdomain(target_host: str, base_host: str) -> bool:
    t_host = target_host.casefold().removeprefix("www.")
    b_host = base_host.casefold().removeprefix("www.")
    return t_host == b_host or t_host.endswith("." + b_host)


def _score_candidate_url(url: str, *, base_host: str) -> int:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"}:
        return 0

    hostname = (parsed.hostname or "").casefold()
    if not _is_same_domain_or_subdomain(hostname, base_host):
        return 0

    path = (parsed.path or "/").casefold().strip("/")
    if not path:
        return 100
    if any(hint in path for hint in _IGNORED_PATH_HINTS):
        return 0

    score = 10

    t_host = hostname.removeprefix("www.")
    if any(
        t_host.startswith(token + ".")
        for token in ("ir", "investor", "investors", "finance", "financial")
    ):
        score = max(score, 160)

    for hint, weight in _PAGE_PRIORITY_RULES:
        if hint in path:
            score = max(score, weight)
    if "about" in path:
        score = max(score, 140)
    if "contact" in path:
        score = max(score, 125)
    if "career" in path or "job" in path or "hire" in path:
        score = max(score, 150)
    if any(token in path for token in ("product", "service", "solution")):
        score = max(score, 110)
    if any(token in path for token in ("blog", "news", "press")):
        score = max(score, 95)
    return score


def _prioritize_candidate_urls(urls: list[str], *, source_url: str) -> list[str]:
    parsed_source = urlsplit(source_url)
    base_host = (parsed_source.hostname or "").casefold()
    scored: list[tuple[int, int, str]] = []
    for index, url in enumerate(_dedupe_urls(urls)):
        score = _score_candidate_url(url, base_host=base_host)
        if score <= 0:
            continue
        scored.append((score, index, url))
    scored.sort(key=lambda item: (-item[0], item[1], item[2]))
    return [url for _score, _index, url in scored]


async def _merge_additional_pages(
    client: httpx.AsyncClient,
    *,
    source_url: str,
    timeout: float,
) -> tuple[dict[str, Any], dict[str, Any], bytes, BeautifulSoup, str]:
    """Crawl likely about/careers pages and merge additional evidence."""
    response = await client.get(source_url)
    response.raise_for_status()
    primary_html = response.content[:_MAX_RESPONSE_BYTES]
    soup = BeautifulSoup(primary_html, "html.parser")
    candidate_fields = _extract_fields(soup, source_url=str(response.url))
    evidence = _extract_evidence(soup, source_url=str(response.url))
    parsed_source = urlsplit(str(response.url))
    source_host = parsed_source.hostname or ""

    aggregated_text_blocks = [_html_to_markdown(primary_html)]

    extra_urls = await _discover_sitemap_links(
        client,
        source_url=str(response.url),
        timeout=timeout,
    )
    if _is_financial_host(source_host):
        extra_urls.extend(_discover_financial_seed_urls(str(response.url)))
    extra_urls.extend(_discover_internal_links(soup, source_url=str(response.url)))
    prioritized_urls = _prioritize_candidate_urls(extra_urls, source_url=str(response.url))

    max_pages = _MAX_SITEMAP_PAGES + _MAX_INTERNAL_PAGES
    if _is_financial_host(source_host):
        max_pages += _MAX_FINANCIAL_DISCOVERY_PAGES

    for extra_url in prioritized_urls[:max_pages]:
        try:
            extra_response = await client.get(extra_url)
            extra_response.raise_for_status()
        except Exception:
            continue

        extra_html = extra_response.content[:_MAX_RESPONSE_BYTES]
        extra_soup = BeautifulSoup(extra_html, "html.parser")
        extra_fields = _extract_fields(extra_soup, source_url=str(extra_response.url))
        extra_evidence = _extract_evidence(extra_soup, source_url=str(extra_response.url))
        candidate_fields = _merge_field_candidates(candidate_fields, extra_fields)
        evidence.setdefault("pages", []).append(extra_evidence)
        md_text = _html_to_markdown(extra_html)
        if md_text:
            aggregated_text_blocks.append(md_text)

    return (
        candidate_fields,
        evidence,
        primary_html,
        soup,
        "\n\n---\n\n".join(aggregated_text_blocks),
    )


def _discover_financial_seed_urls(source_url: str) -> list[str]:
    parsed = urlsplit(source_url)
    if not parsed.scheme or not parsed.netloc:
        return []

    base = f"{parsed.scheme}://{parsed.netloc}"
    candidates = [source_url]
    path_seeds = (
        "/finance",
        "/financial",
        "/financials",
        "/investor",
        "/investors",
        "/ir",
        "/investors/financials",
        "/investor-relations",
        "/investor-relations/financials",
        "/sec-filings",
        "/annual-reports",
    )
    for path in path_seeds:
        candidates.append(urljoin(base, path))
    return candidates


def _html_to_markdown(html_bytes: bytes) -> str:
    try:
        html_str = html_bytes.decode(errors="ignore")
        # Strip noisy HTML elements to save tokens
        return markdownify.markdownify(
            html_str, strip=["script", "style", "nav", "footer", "header"]
        ).strip()
    except Exception:
        return ""


async def _discover_sitemap_links(
    client: httpx.AsyncClient,
    *,
    source_url: str,
    timeout: float,
) -> list[str]:
    """Best-effort sitemap discovery for same-host URLs."""
    parsed = urlsplit(source_url)
    if not parsed.scheme or not parsed.netloc:
        return []

    sitemap_urls = [urljoin(source_url, "/sitemap.xml"), urljoin(source_url, "/sitemap_index.xml")]
    collected: list[str] = []

    for sitemap_url in sitemap_urls:
        try:
            _validate_url_ssrf(sitemap_url)
            response = await client.get(sitemap_url, timeout=timeout)
            response.raise_for_status()
        except Exception:
            continue

        try:
            root = ET.fromstring(response.content[:_MAX_RESPONSE_BYTES])
        except ET.ParseError:
            continue

        for element in root.iter():
            if element.tag.rsplit("}", 1)[-1].casefold() != "loc":
                continue
            value = (element.text or "").strip()
            if not value:
                continue
            absolute = urljoin(source_url, value)
            parsed_extra = urlsplit(absolute)
            if parsed_extra.scheme not in {"http", "https"}:
                continue
            if not _is_same_domain_or_subdomain(parsed_extra.hostname or "", parsed.hostname or ""):
                continue
            if absolute not in collected:
                collected.append(absolute)

    return collected[:8]


def _dedupe_urls(urls: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for url in urls:
        if url in seen:
            continue
        seen.add(url)
        deduped.append(url)
    return deduped


def _merge_field_candidates(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in extra.items():
        if key == "additionalFields":
            merged.setdefault("additionalFields", {})
            merged["additionalFields"].update(value or {})
            continue
        current = merged.get(key)
        if current in (None, "", [], {}):
            merged[key] = value
            continue
        if (
            key in {"keywords", "technologies"}
            and isinstance(current, list)
            and isinstance(value, list)
        ):
            merged[key] = list(dict.fromkeys([*current, *value]))
    return merged


async def _browser_fallback(
    source_url: str,
    timeout: float,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    settings = get_settings()
    if not settings.website_browser_fallback_enabled:
        return None
    try:
        from playwright.async_api import async_playwright
    except Exception:
        return None

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            page.set_default_timeout(settings.website_browser_timeout_seconds * 1000)
            await page.goto(source_url, wait_until="networkidle")
            html = await page.content()
            await browser.close()
    except Exception as exc:
        logger.warning(
            "website_browser_fallback_failed",
            extra={"url": source_url, "error": str(exc)},
        )
        return None

    soup = BeautifulSoup(html, "html.parser")
    return (
        _extract_fields(soup, source_url=source_url),
        _extract_evidence(soup, source_url=source_url),
    )


# ---------------------------------------------------------------------------
# Adapter
# ---------------------------------------------------------------------------


class HttpWebsiteAdapter:
    """SSRF-safe HTTP website crawling adapter.

    Uses httpx with redirect following. Each redirect target is validated
    against SSRF rules before the request continues. Extracts meta tags
    and OG fields using BeautifulSoup (html.parser, no external dependency).
    """

    async def collect(self, request: SourceRequest) -> SourceResult:
        now = datetime.now(tz=UTC)
        target = request.target

        # Ensure scheme exists for user inputs like "acme.com"
        if not target.startswith(("http://", "https://")):
            target = f"https://{target}"

        # SSRF pre-flight on the original URL.
        try:
            _validate_url_ssrf(target)
        except SsrfError as exc:
            logger.warning(
                "website_ssrf_rejected",
                extra={"url": target, "reason": exc.detail},
            )
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_UNSAFE_TARGET,
                failure_detail=exc.detail,
                observed_at=now,
            )

        # Calculate remaining time until deadline.
        remaining = (request.deadline - now).total_seconds()
        timeout = max(1.0, min(remaining, _DEFAULT_TIMEOUT_SECONDS))

        try:
            result = await self._fetch_and_parse(target, timeout=timeout)
        except SsrfError as exc:
            # Raised during redirect validation.
            logger.warning(
                "website_ssrf_redirect_rejected",
                extra={"original_url": target, "reason": exc.detail},
            )
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_UNSAFE_TARGET,
                failure_detail=f"Redirect target rejected: {exc.detail}",
                observed_at=datetime.now(tz=UTC),
            )
        except httpx.TimeoutException:
            logger.info("website_timeout", extra={"url": target})
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_TIMEOUT,
                failure_detail="HTTP request exceeded deadline.",
                observed_at=datetime.now(tz=UTC),
            )
        except httpx.TooManyRedirects:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_UNSAFE_TARGET,
                failure_detail="Too many redirects.",
                observed_at=datetime.now(tz=UTC),
            )
        except httpx.ConnectError as exc:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_UNAVAILABLE,
                failure_detail=f"Connection error: {exc}",
                observed_at=datetime.now(tz=UTC),
            )
        except httpx.HTTPStatusError as exc:
            return self._map_http_error(exc)
        except Exception as exc:
            logger.exception("website_unexpected_error", extra={"url": target})
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_UNAVAILABLE,
                failure_detail=f"Unexpected error: {type(exc).__name__}",
                observed_at=datetime.now(tz=UTC),
            )

        return result

    async def _fetch_and_parse(self, url: str, *, timeout: float) -> SourceResult:
        """Perform the HTTP request with SSRF-checked redirect following."""
        now = datetime.now(tz=UTC)

        # Custom event hook to validate each redirect target.
        async def _on_redirect(response: httpx.Response) -> None:
            location = response.headers.get("location", "")
            if location:
                absolute_location = urljoin(str(response.url), location)
                _validate_url_ssrf(absolute_location)  # raises SsrfError on failure

        async with httpx.AsyncClient(
            follow_redirects=True,
            max_redirects=_MAX_REDIRECTS,
            timeout=timeout,
            headers={"User-Agent": _USER_AGENT},
            event_hooks={"response": [_on_redirect]},
        ) as client:
            try:
                (
                    candidate_fields,
                    evidence,
                    primary_html,
                    primary_soup,
                    aggregated_text,
                ) = await _merge_additional_pages(client, source_url=url, timeout=timeout)
            except httpx.TimeoutException:
                logger.info("website_timeout", extra={"url": url})
                return failed_result(
                    _SOURCE_TYPE,
                    failure_code=FailureCode.SOURCE_TIMEOUT,
                    failure_detail="HTTP request exceeded deadline.",
                    observed_at=datetime.now(tz=UTC),
                )
            except httpx.TooManyRedirects:
                return failed_result(
                    _SOURCE_TYPE,
                    failure_code=FailureCode.SOURCE_UNSAFE_TARGET,
                    failure_detail="Too many redirects.",
                    observed_at=datetime.now(tz=UTC),
                )
            except httpx.ConnectError as exc:
                return failed_result(
                    _SOURCE_TYPE,
                    failure_code=FailureCode.SOURCE_UNAVAILABLE,
                    failure_detail=f"Connection error: {exc}",
                    observed_at=datetime.now(tz=UTC),
                )
            except httpx.HTTPStatusError as exc:
                return self._map_http_error(exc)
            except Exception as exc:
                logger.exception("website_unexpected_error", extra={"url": url})
                return failed_result(
                    _SOURCE_TYPE,
                    failure_code=FailureCode.SOURCE_UNAVAILABLE,
                    failure_detail=f"Unexpected error: {type(exc).__name__}",
                    observed_at=datetime.now(tz=UTC),
                )

        evidence["recovery_text"] = aggregated_text
        candidate_fields = normalize_crawl_payload(candidate_fields, source_type=_SOURCE_TYPE)
        if _is_js_heavy(primary_soup, primary_html):
            browser_result = await _browser_fallback(url, timeout=timeout)
            if browser_result is not None:
                browser_fields, browser_evidence = browser_result
                candidate_fields = normalize_crawl_payload(
                    _merge_field_candidates(candidate_fields, browser_fields),
                    source_type=_SOURCE_TYPE,
                )
                evidence = _merge_field_candidates(evidence, browser_evidence)

        # If we couldn't extract any useful field, report no-data.
        if not any(candidate_fields.get(k) for k in ("name", "description", "keywords")):
            return skipped_result(
                _SOURCE_TYPE,
                failure_detail="No extractable company fields found.",
                observed_at=datetime.now(tz=UTC),
            )

        return succeeded_result(
            _SOURCE_TYPE,
            candidate_fields=candidate_fields,
            evidence=evidence,
            observed_at=now,
        )

    @staticmethod
    def _map_http_error(exc: httpx.HTTPStatusError) -> SourceResult:
        now = datetime.now(tz=UTC)
        status = exc.response.status_code

        if status == 429:
            retry_after = exc.response.headers.get("retry-after")
            try:
                retry_seconds = float(retry_after) if retry_after else None
            except ValueError:
                retry_seconds = None
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_RATE_LIMITED,
                failure_detail="HTTP 429 Too Many Requests.",
                observed_at=now,
                retry_after_seconds=retry_seconds,
            )
        if status >= 500:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_UNAVAILABLE,
                failure_detail=f"HTTP {status} server error.",
                observed_at=now,
            )
        if status == 404:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_INVALID_INPUT,
                failure_detail="Trang website không tồn tại hoặc đã bị gỡ (HTTP 404).",
                observed_at=now,
            )
        # 4xx (other than 429)
        return failed_result(
            _SOURCE_TYPE,
            failure_code=FailureCode.SOURCE_INVALID_INPUT,
            failure_detail=f"Website từ chối yêu cầu (HTTP {status}).",
            observed_at=now,
        )
