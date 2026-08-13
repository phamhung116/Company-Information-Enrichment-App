import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.adapters.protocols import SourceRequest
from app.adapters.website import HttpWebsiteAdapter, _prioritize_candidate_urls


def _make_request(target: str) -> SourceRequest:
    return SourceRequest(
        attempt_id=uuid.uuid4(),
        company_id=uuid.uuid4(),
        source_type=None,  # type: ignore[arg-type]
        target=target,
        deadline=datetime(2099, 1, 1, tzinfo=UTC),
    )


def _mock_html(url: str, html: bytes):
    import httpx

    response = AsyncMock()
    response.content = html
    response.headers = {"content-type": "text/html; charset=utf-8"}
    response.url = httpx.URL(url)
    response.raise_for_status = MagicMock(return_value=None)
    return response


@pytest.mark.asyncio
async def test_collect_follows_internal_about_link_and_merges_fields(
    monkeypatch: pytest.MonkeyPatch,
):
    import socket

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **kw: [(None, None, None, None, ("93.184.216.34", 80))]
    )

    homepage = b"""
    <html>
      <head>
        <title>Minimax AI</title>
      </head>
      <body>
        <a href="/about">About</a>
      </body>
    </html>
    """
    about_page = b"""
    <html>
      <head>
        <meta name="description" content="Minimax AI builds applied AI products.">
        <meta name="keywords" content="ai, platform, llm">
      </head>
      <body>
        <p>We build applied AI products for businesses.</p>
      </body>
    </html>
    """

    responses = {
        "https://www.minimax.ai/": _mock_html("https://www.minimax.ai/", homepage),
        "https://www.minimax.ai/about": _mock_html("https://www.minimax.ai/about", about_page),
    }

    async def fake_get(url, *args, **kwargs):
        return responses[str(url)]

    with (
        patch("app.adapters.website.httpx.AsyncClient") as mock_client_cls,
        patch.dict(
            "sys.modules",
            {
                "app.services.financial_extractor": MagicMock(
                    extract_financial_data=AsyncMock(
                        side_effect=AssertionError("financial extractor should not be called")
                    )
                )
            },
        ),
    ):
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(side_effect=fake_get)
        mock_client_cls.return_value = mock_client

        adapter = HttpWebsiteAdapter()
        result = await adapter.collect(_make_request("https://www.minimax.ai/"))

    assert result.outcome == "SUCCEEDED"
    assert result.candidate_fields.get("name") == "Minimax AI"
    assert result.candidate_fields.get("description") == "Minimax AI builds applied AI products."
    assert "ai" in result.candidate_fields.get("keywords", [])


@pytest.mark.asyncio
async def test_collect_uses_about_and_careers_text_for_keywords_and_signals(
    monkeypatch: pytest.MonkeyPatch,
):
    import socket

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **kw: [(None, None, None, None, ("93.184.216.34", 80))]
    )

    homepage = b"""
    <html>
      <head><title>Helius Technologies</title></head>
      <body>
        <a href="/about">About</a>
        <a href="/careers">Careers</a>
      </body>
    </html>
    """
    about_page = b"""
    <html>
      <body>
        <h1>About Helius Technologies</h1>
        <p>Helius delivers cloud, data, automation, and engineering services.</p>
        <p>We help enterprises with platform integration and digital transformation.</p>
      </body>
    </html>
    """
    careers_page = b"""
    <html>
      <body>
        <h1>Careers</h1>
        <p>We are hiring engineers, cloud consultants, and data specialists.</p>
        <p>Join our team and open roles in AI, cloud, and automation.</p>
      </body>
    </html>
    """

    responses = {
        "https://helius-tech.com/": _mock_html("https://helius-tech.com/", homepage),
        "https://helius-tech.com/about": _mock_html("https://helius-tech.com/about", about_page),
        "https://helius-tech.com/careers": _mock_html(
            "https://helius-tech.com/careers", careers_page
        ),
    }

    async def fake_get(url, *args, **kwargs):
        return responses[str(url)]

    with patch("app.adapters.website.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(side_effect=fake_get)
        mock_client_cls.return_value = mock_client

        adapter = HttpWebsiteAdapter()
        result = await adapter.collect(_make_request("https://helius-tech.com/"))

    assert result.outcome == "SUCCEEDED"
    assert result.candidate_fields.get("name") == "Helius Technologies"
    assert "cloud" in result.candidate_fields.get("keywords", [])
    assert "automation" in result.candidate_fields.get("technologies", [])
    assert result.candidate_fields.get("signals")
    assert any(signal["type"] == "HIRING" for signal in result.candidate_fields["signals"])


@pytest.mark.asyncio
async def test_collect_discovers_financial_seed_pages_from_financial_subdomain(
    monkeypatch: pytest.MonkeyPatch,
):
    import socket

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **kw: [(None, None, None, None, ("93.184.216.34", 80))]
    )

    homepage = b"""
    <html>
      <body>
        <p>Investor relations and financial results.</p>
      </body>
    </html>
    """
    finance_page = b"""
    <html>
      <body>
        <h1>Financials</h1>
        <p>Raised series A funding to expand operations.</p>
      </body>
    </html>
    """
    investor_page = b"""
    <html>
      <body>
        <h1>Investor Relations</h1>
        <p>Annual reports and financial statements.</p>
      </body>
    </html>
    """

    responses = {
        "https://finance.orbitlabs.example/": _mock_html(
            "https://finance.orbitlabs.example/", homepage
        ),
        "https://finance.orbitlabs.example/finance": _mock_html(
            "https://finance.orbitlabs.example/finance", finance_page
        ),
        "https://finance.orbitlabs.example/investor": _mock_html(
            "https://finance.orbitlabs.example/investor", investor_page
        ),
    }

    async def fake_get(url, *args, **kwargs):
        return responses[str(url)]

    with patch("app.adapters.website.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(side_effect=fake_get)
        mock_client_cls.return_value = mock_client

        adapter = HttpWebsiteAdapter()
        result = await adapter.collect(_make_request("https://finance.orbitlabs.example/"))

    assert result.outcome == "SUCCEEDED"
    assert result.candidate_fields.get("signals")
    assert any(signal["type"] == "GROWTH" for signal in result.candidate_fields["signals"])
    assert result.evidence.get("pages")
    assert len(result.evidence["pages"]) <= 5


@pytest.mark.asyncio
async def test_collect_discovers_sitemap_and_contact_socials(monkeypatch: pytest.MonkeyPatch):
    import socket

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **kw: [(None, None, None, None, ("93.184.216.34", 80))]
    )

    homepage = b"""
    <html>
      <head>
        <meta property="og:site_name" content="Orbit Labs">
      </head>
      <body>
        <a href="/contact">Contact</a>
        <a href="https://www.linkedin.com/company/orbit-labs/">LinkedIn</a>
        <a href="mailto:hello@orbitlabs.example">Email us</a>
      </body>
    </html>
    """
    sitemap = b"""
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://orbitlabs.example/about</loc></url>
      <url><loc>https://orbitlabs.example/careers</loc></url>
    </urlset>
    """
    about_page = b"""
    <html>
      <body>
        <p>Orbit Labs builds cloud automation and AI platform tools.</p>
        <p>Phone: <a href="tel:+65 6000 1234">+65 6000 1234</a></p>
      </body>
    </html>
    """
    careers_page = b"""
    <html>
      <body>
        <p>We're hiring platform engineers and data engineers.</p>
      </body>
    </html>
    """

    responses = {
        "https://orbitlabs.example/": _mock_html("https://orbitlabs.example/", homepage),
        "https://orbitlabs.example/sitemap.xml": _mock_html(
            "https://orbitlabs.example/sitemap.xml", sitemap
        ),
        "https://orbitlabs.example/sitemap_index.xml": _mock_html(
            "https://orbitlabs.example/sitemap_index.xml", b"<empty/>"
        ),
        "https://orbitlabs.example/about": _mock_html(
            "https://orbitlabs.example/about", about_page
        ),
        "https://orbitlabs.example/careers": _mock_html(
            "https://orbitlabs.example/careers", careers_page
        ),
        "https://orbitlabs.example/contact": _mock_html(
            "https://orbitlabs.example/contact",
            b"<html><body><p>Contact Orbit Labs.</p></body></html>",
        ),
    }

    async def fake_get(url, *args, **kwargs):
        return responses[str(url)]

    with patch("app.adapters.website.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(side_effect=fake_get)
        mock_client_cls.return_value = mock_client

        adapter = HttpWebsiteAdapter()
        result = await adapter.collect(_make_request("https://orbitlabs.example/"))

    assert result.outcome == "SUCCEEDED"
    assert result.candidate_fields.get("name") == "Orbit Labs"
    assert result.candidate_fields.get("company_phone") == "+65 6000 1234"
    assert (
        result.candidate_fields.get("additionalFields", {}).get("email")
        == "hello@orbitlabs.example"
    )
    assert "https://www.linkedin.com/company/orbit-labs/" in result.candidate_fields.get(
        "sourceUrls", []
    )
    assert result.candidate_fields.get("signals")
    assert any(signal["type"] == "HIRING" for signal in result.candidate_fields["signals"])


def test_prioritize_candidate_urls_prefers_high_value_pages() -> None:
    urls = [
        "https://orbitlabs.example/privacy",
        "https://orbitlabs.example/blog/launch",
        "https://orbitlabs.example/jobs",
        "https://orbitlabs.example/contact",
        "https://orbitlabs.example/about-us",
        "https://orbitlabs.example/solutions/platform",
        "https://orbitlabs.example/terms",
    ]

    prioritized = _prioritize_candidate_urls(urls, source_url="https://orbitlabs.example/")

    assert prioritized[:4] == [
        "https://orbitlabs.example/jobs",
        "https://orbitlabs.example/about-us",
        "https://orbitlabs.example/contact",
        "https://orbitlabs.example/solutions/platform",
    ]
    assert "https://orbitlabs.example/privacy" not in prioritized
    assert "https://orbitlabs.example/terms" not in prioritized


@pytest.mark.asyncio
async def test_collect_uses_browser_fallback_for_js_heavy_page(monkeypatch: pytest.MonkeyPatch):
    import socket

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **kw: [(None, None, None, None, ("93.184.216.34", 80))]
    )

    html = b"""
    <html>
      <head>
        <script>window.__NEXT_DATA__ = {};</script>
      </head>
      <body><div id="root"></div></body>
    </html>
    """

    mock_response = _mock_html("https://example.com/", html)

    async def fake_browser(*args, **kwargs):
        return (
            {
                "name": "Example Corp",
                "description": "Rendered by browser fallback.",
                "additionalFields": {},
            },
            {"source_url": "https://example.com/"},
        )

    with (
        patch("app.adapters.website.httpx.AsyncClient") as mock_client_cls,
        patch("app.adapters.website._browser_fallback", new=AsyncMock(side_effect=fake_browser)),
    ):
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client_cls.return_value = mock_client

        adapter = HttpWebsiteAdapter()
        result = await adapter.collect(_make_request("https://example.com/"))

    assert result.outcome == "SUCCEEDED"
    assert result.candidate_fields.get("name") == "Example Corp"
    assert result.candidate_fields.get("description") == "Rendered by browser fallback."
