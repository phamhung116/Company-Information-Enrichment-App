from app.adapters.linkedin import (
    _map_company_profile_actor,
    _map_posts_actor,
    _merge_actor_payloads,
)
from app.enrichment.normalize import normalize_crawl_payload
from app.models.enums import SourceType


def test_linkedin_company_output_maps_raw_actor_fields() -> None:
    item = {
        "name": "Acme Corp",
        "companyName": "Acme Corporation",
        "linkedinUrl": "https://www.linkedin.com/company/acme/",
        "about": "Acme builds enterprise software.",
        "industries": ["Software Development", "Technology"],
        "employeeCount": "250",
        "founded": 2010,
        "websiteUrl": "acme.example",
        "addressLocality": "Ho Chi Minh City",
        "addressCountry": "Vietnam",
        "followers": 1200,
        "companyType": "Privately Held",
        "companySize": "201-500 employees",
        "companySizeBucket": "201-500",
        "specialities": ["AI", "Cloud"],
        "similarCompanies": [{"name": "Other"}],
        "jobsSearchUrl": "https://www.linkedin.com/jobs/acme-jobs-worldwide",
        "logoUrl": "https://cdn.example/logo.png",
        "sourceCountry": "US",
    }

    candidate_fields, evidence = _map_company_profile_actor(
        item, target_url="https://www.linkedin.com/company/acme/"
    )

    assert candidate_fields["name"] == "Acme Corp"
    assert candidate_fields["linkedin"] == "https://linkedin.com/company/acme"
    assert candidate_fields["description"] == "Acme builds enterprise software."
    assert candidate_fields["industry"] == "Software Development"
    assert candidate_fields["employee_count"] == 250
    assert candidate_fields["founded_year"] == 2010
    assert candidate_fields["website"] == "https://acme.example"
    assert candidate_fields["city"] == "Ho Chi Minh City"
    assert candidate_fields["country"] == "Vietnam"
    assert candidate_fields["additionalFields"]["linkedinFollowers"] == 1200
    assert candidate_fields["additionalFields"]["companySize"] == "201-500 employees"
    assert candidate_fields["additionalFields"]["companySizeBucket"] == "201-500"
    assert candidate_fields["additionalFields"]["hq"] is None
    assert (
        candidate_fields["additionalFields"]["jobsSearchUrl"]
        == "https://www.linkedin.com/jobs/acme-jobs-worldwide"
    )
    assert evidence["follower_count"] == 1200


def test_linkedin_merge_actor_payloads_keeps_people_and_signals() -> None:
    merged = _merge_actor_payloads(
        [
            {
                "people": [{"name": "A"}],
                "signals": [{"type": "LINKEDIN_POST"}],
                "additionalFields": {"x": 1},
            },
            {"people": [{"name": "B"}], "additionalFields": {"y": 2}},
        ]
    )

    assert merged["people"] == [{"name": "A"}, {"name": "B"}]
    assert merged["signals"] == [{"type": "LINKEDIN_POST"}]
    assert merged["additionalFields"] == {"x": 1, "y": 2}


def test_linkedin_posts_actor_maps_posts_to_signals() -> None:
    candidate_fields, evidence = _map_posts_actor(
        [
            {
                "text": "We are expanding our engineering team.",
                "postedAt": "2026-08-13T09:00:00Z",
            }
        ],
        target_url="https://www.linkedin.com/company/acme/",
    )

    assert candidate_fields["signals"] == [
        {
            "type": "LINKEDIN_POST",
            "content": "We are expanding our engineering team.",
            "event_date": "2026-08-13T09:00:00Z",
            "source_url": "https://www.linkedin.com/company/acme/",
        }
    ]
    assert candidate_fields["additionalFields"]["recentPosts"][0]["content"]
    assert evidence["post_count"] == 1


def test_normalize_crawl_payload_flattens_additional_fields() -> None:
    normalized = normalize_crawl_payload(
        {
            "name": "Rikkeisoft",
            "additionalFields": {
                "hq": "Hanoi",
                "companyType": "Privately Held",
            },
        },
        source_type=SourceType.LINKEDIN,
    )

    assert normalized["name"] == "Rikkeisoft"
    assert normalized["additionalFields"] == {
        "hq": "Hanoi",
        "companyType": "Privately Held",
    }


def test_linkedin_company_output_handles_supabase_style_payload() -> None:
    item = {
        "slug": "supabase",
        "linkedinUrl": "https://www.linkedin.com/company/supabase",
        "name": "Supabase",
        "website": "supabase.com",
        "websiteUrl": "https://supabase.com",
        "industry": "IT Services and IT Consulting",
        "companyType": "Privately Held",
        "companySize": "201-500 employees",
        "founded": 2020,
        "description": "Build in a weekend. Scale to millions.",
        "employeeCount": 413,
        "followers": 112507,
        "addressLocality": "Global",
        "addressCountry": "US",
        "headquarters": "Global",
        "logoUrl": "https://media.licdn.com/logo.png",
        "sourceCountry": "US",
        "jobsSearchUrl": "https://www.linkedin.com/jobs/supabase-jobs-worldwide",
    }

    candidate_fields, evidence = _map_company_profile_actor(
        item, target_url="https://www.linkedin.com/company/supabase"
    )

    assert candidate_fields["website"] == "https://supabase.com"
    assert candidate_fields["employee_count"] == 413
    assert candidate_fields["founded_year"] == 2020
    assert candidate_fields["city"] == "Global"
    assert candidate_fields["country"] == "US"
    assert candidate_fields["additionalFields"]["linkedinFollowers"] == 112507
    assert candidate_fields["additionalFields"]["companyType"] == "Privately Held"
    assert candidate_fields["additionalFields"]["companySize"] == "201-500 employees"
    assert candidate_fields["additionalFields"]["hq"] == "Global"
    assert evidence["follower_count"] == 112507
