from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.enrichment.validation import validate_company_for_recovery


def test_validate_company_for_recovery_flags_missing_and_misplaced_fields() -> None:
    company = SimpleNamespace(
        name="Acme",
        website="https://acme.example",
        linkedin=None,
        facebook=None,
        twitter=None,
        street=None,
        city=None,
        state=None,
        country=None,
        postcode=None,
        company_phone=None,
        industry="Software",
        employee_count=25,
        founded_year=2020,
        sic_codes=None,
        naics_codes=None,
        keywords=[],
        technologies=[],
        parent_company_name=None,
        retail_locations=None,
        annual_revenue_usd=None,
        total_funding=Decimal("22000000"),
        latest_funding_round="Series B",
        latest_funding_amount=Decimal("22000000"),
        last_raised_at=date(2023, 5, 22),
        fit_score=None,
        company_stage=None,
        budget_signal=None,
        budget_signal_origin=None,
        potential_fit=None,
        tech_stack=None,
        bant_timeline=None,
        budget_evidence=None,
        fit_note=None,
        bg_summary=None,
        bg_overview=None,
        bg_business_model=None,
        bg_market_growth=None,
        bg_tech_team=None,
        bg_tech_landscape=None,
        bg_pain_points=None,
        bg_roadmap=None,
        bg_call_brief=None,
        additional_fields={
            "annualRevenueUsd": "12345",
            "shortDescription": "Acme builds software",
        },
    )

    result = validate_company_for_recovery(company)

    assert "annual_revenue_usd" in result.missing_fields
    assert "street" in result.missing_fields
    assert any(
        issue.field_name == "annual_revenue_usd" and issue.issue_type == "MISPLACED_CANONICAL"
        for issue in result.issues
    )
    assert result.needs_recovery
