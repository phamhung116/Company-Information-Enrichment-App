from urllib.parse import quote_plus, urljoin

from app.models.tables import Company


def resolve_source_targets(company: Company) -> dict[str, str | None]:
    """Resolve effective crawl targets while preserving explicit user overrides."""
    overrides = company.source_targets or {}
    website = company.website
    linkedin = company.linkedin

    if "careers" in overrides:
        careers = overrides["careers"]
    else:
        careers = urljoin(website, "/careers") if website else None

    if "news" in overrides:
        news = overrides["news"]
    else:
        news = (
            f"https://news.google.com/search?q={quote_plus(company.name)}"
            if company.name and (website or linkedin)
            else None
        )

    return {
        "website": website,
        "linkedin": linkedin,
        "careers": careers,
        "news": news,
    }
