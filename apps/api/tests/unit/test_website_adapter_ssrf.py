"""Unit tests for SSRF validation in the website adapter."""

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.adapters.protocols import FailureCode, SourceRequest
from app.adapters.website import HttpWebsiteAdapter, SsrfError, _validate_url_ssrf


def _make_request(target: str) -> SourceRequest:
    return SourceRequest(
        attempt_id=uuid.uuid4(),
        company_id=uuid.uuid4(),
        source_type=None,  # type: ignore[arg-type]
        target=target,
        deadline=datetime(2099, 1, 1, tzinfo=UTC),
    )


def test_http_404_is_reported_as_a_missing_website_page_in_vietnamese() -> None:
    request = httpx.Request("GET", "https://acme.example/missing")
    response = httpx.Response(404, request=request)
    result = HttpWebsiteAdapter._map_http_error(
        httpx.HTTPStatusError("not found", request=request, response=response)
    )

    assert result.outcome == "FAILED"
    assert result.failure_code == FailureCode.SOURCE_INVALID_INPUT
    assert result.failure_detail == "Trang website không tồn tại hoặc đã bị gỡ (HTTP 404)."


# ---------------------------------------------------------------------------
# _validate_url_ssrf — blocking rules
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/admin",
        "http://localhost:8080/",
        "http://127.0.0.1/",
        "http://127.0.0.1:8080/path",
        "http://127.1.2.3/",
        "http://[::1]/",
        "http://192.168.1.100/",
        "http://192.168.0.1:9000/",
        "http://10.0.0.1/",
        "http://10.255.255.255/",
        "http://172.16.0.1/",
        "http://172.31.255.255/",
        "http://169.254.169.254/latest/meta-data/",  # AWS metadata
        "http://169.254.1.1/",
    ],
)
def test_ssrf_blocked_private_and_loopback(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Private, loopback, and link-local addresses must be rejected."""
    import socket

    # Mock DNS resolution so no real DNS query is made in tests.
    parsed_host = url.split("//")[1].split("/")[0]
    # Remove port
    if parsed_host.startswith("["):
        # IPv6: [::1] or [::1]:8080
        host = parsed_host.split("]")[0].lstrip("[")
    else:
        host = parsed_host.split(":")[0]

    if "::1" in host or host == "::1":
        mock_ip = "::1"
    elif host == "localhost":
        mock_ip = "127.0.0.1"
    else:
        mock_ip = host

    mock_infos = [(None, None, None, None, (mock_ip, 80))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: mock_infos)

    with pytest.raises(SsrfError):
        _validate_url_ssrf(url)


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/file",
        "file:///etc/passwd",
        "ssh://user@host",
        "gopher://host/path",
    ],
)
def test_ssrf_blocked_non_http_schemes(url: str) -> None:
    """Non-http/https schemes must be rejected without DNS lookup."""
    with pytest.raises(SsrfError, match="Scheme"):
        _validate_url_ssrf(url)


def test_ssrf_blocked_credentials_in_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """URLs with embedded credentials must be rejected."""
    with pytest.raises(SsrfError, match="credentials"):
        _validate_url_ssrf("http://user:pass@example.com/")


def test_ssrf_blocked_empty_hostname() -> None:
    with pytest.raises(SsrfError):
        _validate_url_ssrf("http:///path")


# ---------------------------------------------------------------------------
# _validate_url_ssrf — allowed cases
# ---------------------------------------------------------------------------


def test_ssrf_allows_public_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    mock_infos = [(None, None, None, None, ("93.184.216.34", 80))]  # example.com
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: mock_infos)

    # Should not raise
    _validate_url_ssrf("https://example.com/")


def test_ssrf_allows_https(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    mock_infos = [(None, None, None, None, ("93.184.216.34", 443))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: mock_infos)

    _validate_url_ssrf("https://example.com/path?q=1")


# ---------------------------------------------------------------------------
# HttpWebsiteAdapter.collect — SSRF integration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_collect_returns_unsafe_target_for_private_ip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """collect() should return SOURCE_UNSAFE_TARGET for private IP targets."""
    import socket

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **kw: [(None, None, None, None, ("10.0.0.1", 80))]
    )
    adapter = HttpWebsiteAdapter()
    result = await adapter.collect(_make_request("http://internal.corp/"))
    assert result.outcome == "FAILED"
    assert result.failure_code == FailureCode.SOURCE_UNSAFE_TARGET


@pytest.mark.asyncio
async def test_collect_returns_unsafe_target_for_localhost() -> None:
    adapter = HttpWebsiteAdapter()
    result = await adapter.collect(_make_request("http://localhost/admin"))
    assert result.outcome == "FAILED"
    assert result.failure_code == FailureCode.SOURCE_UNSAFE_TARGET


@pytest.mark.asyncio
async def test_collect_returns_timeout_on_httpx_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    import httpx

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **kw: [(None, None, None, None, ("93.184.216.34", 80))]
    )
    # Patch _fetch_and_parse to raise TimeoutException.
    with patch.object(
        HttpWebsiteAdapter,
        "_fetch_and_parse",
        new_callable=AsyncMock,
        side_effect=httpx.ReadTimeout("timed out", request=None),
    ):
        adapter = HttpWebsiteAdapter()
        result = await adapter.collect(_make_request("https://example.com/"))

    assert result.outcome == "FAILED"
    assert result.failure_code == FailureCode.SOURCE_TIMEOUT


@pytest.mark.asyncio
async def test_collect_extracts_fields_from_html(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **kw: [(None, None, None, None, ("93.184.216.34", 80))]
    )

    html_content = b"""
    <html>
    <head>
        <title>Acme Corp</title>
        <meta name="description" content="Acme builds great software.">
        <meta property="og:site_name" content="Acme Corporation">
        <meta name="keywords" content="software, cloud, enterprise">
    </head>
    <body><h1>Welcome</h1></body>
    </html>
    """

    import httpx

    mock_response = AsyncMock()
    mock_response.content = html_content
    mock_response.headers = {"content-type": "text/html; charset=utf-8"}
    mock_response.url = httpx.URL("https://example.com/")
    mock_response.raise_for_status = MagicMock(return_value=None)

    with patch("app.adapters.website.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client_cls.return_value = mock_client

        adapter = HttpWebsiteAdapter()
        result = await adapter.collect(_make_request("https://example.com/"))

    assert result.outcome == "SUCCEEDED"
    assert result.candidate_fields.get("name") == "Acme Corporation"  # og:site_name wins
    assert "software" in result.candidate_fields.get("keywords", [])
    assert result.evidence.get("meta_description") == "Acme builds great software."
