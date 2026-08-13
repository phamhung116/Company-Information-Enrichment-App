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


def _field_evidence(*paths: str) -> list[dict]:
    return [
        {
            "fieldPath": path,
            "evidenceStatus": "INFERRED",
            "confidence": 0.8,
            "reason": "Supported by the supplied source snapshot.",
            "evidenceRefs": ["source-attempt:test"],
        }
        for path in paths
    ]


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
        "contactApproaches": [],
        "fieldEvidence": _field_evidence(
            "fitScore",
            "opportunityTypes",
            "budgetSignal",
            "companyStage",
            "techStack",
            "bantTimeline",
            "budgetEvidence",
            "fitNote",
            "callBrief",
            "background.summary",
            "background.overview",
        ),
    }

    validated = OpportunityAnalysisOutput.model_validate(provider_output)

    assert validated.model_dump(mode="json") == provider_output


def test_synthesized_summary_contract_is_concise() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    summary_schema = schema["properties"]["background"]["properties"]["summary"]
    assert summary_schema["maxLength"] == 500
    assert "UNKNOWN" in schema["properties"]["budgetSignal"]["enum"]
    assert "fieldEvidence" in schema["required"]
    assert "contactApproaches" in schema["required"]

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


def test_unknown_ai_budget_is_valid_when_evidence_is_absent() -> None:
    validated = OpportunityAnalysisOutput.model_validate(
        {
            "fitScore": 40,
            "opportunityTypes": [],
            "budgetSignal": "UNKNOWN",
            "callBrief": "Confirm budget and priorities during discovery.",
            "fieldEvidence": [
                *_field_evidence("fitScore", "opportunityTypes", "callBrief"),
                {
                    "fieldPath": "budgetSignal",
                    "evidenceStatus": "UNKNOWN",
                    "confidence": 0,
                    "reason": "No budget evidence was collected.",
                    "evidenceRefs": [],
                },
            ],
        }
    )

    assert validated.budgetSignal.value == "UNKNOWN"


def test_unknown_ai_budget_rejects_fabricated_evidence_reference() -> None:
    with pytest.raises(ValueError, match="UNKNOWN evidence"):
        OpportunityAnalysisOutput.model_validate(
            {
                "fitScore": 40,
                "opportunityTypes": [],
                "budgetSignal": "UNKNOWN",
                "callBrief": "Confirm budget.",
                "fieldEvidence": [
                    *_field_evidence("fitScore", "opportunityTypes", "callBrief"),
                    {
                        "fieldPath": "budgetSignal",
                        "evidenceStatus": "UNKNOWN",
                        "confidence": 0,
                        "reason": "No budget evidence was collected.",
                        "evidenceRefs": ["source-attempt:invented"],
                    },
                ],
            }
        )
