import json
from pathlib import Path

import pytest

from app.enrichment.analysis import OpportunityAnalysisOutput

SCHEMA_PATH = (
    Path(__file__).parents[4]
    / "specs"
    / "001-company-enrichment-mvp"
    / "contracts"
    / "opportunity-analysis.schema.json"
)


def test_prompt_driven_provider_values_round_trip_without_substitution() -> None:
    provider_output = {
        "fitScore": 37,
        "opportunityTypes": ["AI_PLATFORM"],
        "budgetSignal": "MEDIUM",
        "companyStage": "Prompt-directed stage",
        "techStack": ["PostgreSQL"],
        "bantTimeline": "Prompt-directed timeline",
        "budgetEvidence": "Evidence selected under the captured prompt.",
        "fitNote": "Assessment selected under the captured prompt.",
        "callBrief": "Approach selected under the captured prompt.",
        "background": {
            "summary": "Concise synthesized context.",
            "overview": "Prompt-directed overview.",
            "businessModel": None,
            "marketGrowth": None,
            "techTeam": None,
            "techLandscape": None,
            "painPoints": None,
            "roadmap": None,
        },
    }

    validated = OpportunityAnalysisOutput.model_validate(provider_output)

    assert validated.model_dump(mode="json") == provider_output


def test_synthesized_summary_contract_is_concise() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    summary_schema = schema["properties"]["background"]["properties"]["summary"]
    assert summary_schema["maxLength"] == 500

    with pytest.raises(ValueError):
        OpportunityAnalysisOutput.model_validate(
            {
                "fitScore": 50,
                "opportunityTypes": [],
                "budgetSignal": "LOW",
                "callBrief": "Prompt-directed brief.",
                "background": {"summary": "x" * 501},
            }
        )
