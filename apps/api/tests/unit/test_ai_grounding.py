import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.enrichment.analysis import (
    AiOutputContractError,
    OpportunityAnalysisOutput,
    _validate_contact_approaches,
    _validate_evidence_references,
)
from app.enrichment.evidence import build_source_snapshots
from app.llm_skills.loader import load_opportunity_analysis_skill
from app.models.enums import SourceType


def _core_output(evidence_ref: str) -> OpportunityAnalysisOutput:
    return OpportunityAnalysisOutput.model_validate(
        {
            "fitScore": 65,
            "opportunityTypes": ["PROJECT_BASED"],
            "budgetSignal": "LOW",
            "callBrief": "Validate the inferred project need during discovery.",
            "fieldEvidence": [
                {
                    "fieldPath": field,
                    "evidenceStatus": "INFERRED",
                    "confidence": 0.7,
                    "reason": "Derived from the cited company evidence.",
                    "evidenceRefs": [evidence_ref],
                }
                for field in ("fitScore", "opportunityTypes", "budgetSignal", "callBrief")
            ],
        }
    )


def test_source_snapshots_include_sanitized_raw_evidence_and_stable_reference() -> None:
    attempt_id = uuid.uuid4()
    snapshots = build_source_snapshots(
        [
            SimpleNamespace(
                id=attempt_id,
                source_type=SourceType.WEBSITE,
                request_target="https://acme.example",
                normalized_snapshot={"name": "Acme"},
                raw_snapshot={"title": "Acme — Official site"},
                finished_at=datetime(2026, 8, 12, tzinfo=UTC),
            )
        ]
    )

    assert snapshots == [
        {
            "evidence_ref": f"source-attempt:{attempt_id}",
            "source_attempt_id": str(attempt_id),
            "source_type": "WEBSITE",
            "source_reliability": "PRIMARY_OFFICIAL",
            "source_url": "https://acme.example",
            "observed_at": "2026-08-12T00:00:00+00:00",
            "normalized_data": {"name": "Acme"},
            "supporting_evidence": {"title": "Acme — Official site"},
        }
    ]


def test_source_snapshots_preserve_missing_data_without_fabrication() -> None:
    snapshots = build_source_snapshots(
        [
            SimpleNamespace(
                id=uuid.uuid4(),
                source_type=SourceType.NEWS,
                request_target=None,
                normalized_snapshot=None,
                raw_snapshot=None,
                finished_at=None,
            )
        ]
    )

    assert snapshots[0]["normalized_data"] == {}
    assert snapshots[0]["supporting_evidence"] == {}
    assert snapshots[0]["source_url"] is None
    assert snapshots[0]["observed_at"] is None


def test_source_snapshots_bound_analysis_payload_without_mutating_audit_data() -> None:
    recovery_text = "x" * 50_000
    recent_posts = [f"post-{index}-" + ("y" * 5_000) for index in range(50)]
    raw_snapshot = {"recovery_text": recovery_text, "nested": {"posts": recent_posts}}
    attempt = SimpleNamespace(
        id=uuid.uuid4(),
        source_type=SourceType.WEBSITE,
        request_target="https://acme.example",
        normalized_snapshot={"name": "Acme", "additionalFields": {"posts": recent_posts}},
        raw_snapshot=raw_snapshot,
        finished_at=datetime(2026, 8, 12, tzinfo=UTC),
    )

    snapshot = build_source_snapshots([attempt])[0]

    assert len(snapshot["supporting_evidence"]["recovery_text"]) < len(recovery_text)
    assert len(snapshot["supporting_evidence"]["nested"]["posts"]) == 30
    assert len(snapshot["normalized_data"]["additionalFields"]["posts"]) == 30
    assert raw_snapshot["recovery_text"] == recovery_text
    assert len(raw_snapshot["nested"]["posts"]) == 50


def test_ai_output_may_only_cite_references_supplied_to_that_attempt() -> None:
    output = _core_output("source-attempt:invented")

    with pytest.raises(AiOutputContractError, match="unknown evidence references"):
        _validate_evidence_references(
            output,
            [{"evidence_ref": "source-attempt:actual"}],
        )


def test_contact_approaches_must_cover_only_supplied_real_contacts() -> None:
    contact_id = uuid.uuid4()
    evidence_ref = "source-attempt:actual"
    payload = _core_output(evidence_ref).model_dump(mode="json")
    payload["contactApproaches"] = [
        {
            "contactId": str(uuid.uuid4()),
            "approach": "Invented contact guidance.",
            "evidenceRefs": [evidence_ref],
        }
    ]
    output = OpportunityAnalysisOutput.model_validate(payload)

    with pytest.raises(AiOutputContractError, match="do not match supplied contacts"):
        _validate_contact_approaches(
            output,
            [
                {
                    "evidence_ref": evidence_ref,
                    "contact_candidates": [{"contactId": str(contact_id)}],
                }
            ],
        )


def test_runtime_loader_includes_reference_routing_and_skill_content() -> None:
    guidance = load_opportunity_analysis_skill()

    assert "Opportunity Analysis Runtime Skill" in guidance
    assert "Do not assert a factual company value" in guidance
    assert "Extraction Rules" in guidance
    assert "Scoring Guidance" in guidance
    assert "Output Field Guide" in guidance
    assert "mentor CSV is a reference pattern, not ground truth" in guidance
    assert "Do not apply hidden fixed weights" in guidance
    assert 'name="evidence-grounding.md"' in guidance
    assert "Always: before reading source data" in guidance
    assert 'name="scoring-guidance.md"' in guidance
    assert "Only after extraction" in guidance
    assert 'name="mentor-example-notes.md"' in guidance
    assert "never as evidence, criteria, or a scoring answer key" in guidance
    assert "fieldPath" in guidance
    assert "evidenceStatus" in guidance
    assert "Never use `field`, `status`" in guidance
    assert "A fact can support an inference without making the inferred conclusion" in guidance
    assert "Do not use `LOW` merely because budget evidence is missing" in guidance
    assert "Do not return `INFERRED` with an empty `evidenceRefs` array" in guidance
    assert "do not recommend rejecting or avoiding the company solely" in guidance
    assert "Never say hiring, expansion, or company size proves" in guidance
    assert "does not prove that the vacancy requires that stack" in guidance
    assert "A completed expansion, current product, or current hiring activity" in guidance
    assert "Write every human-readable generated value in Vietnamese" in guidance
    assert "Use two to four Vietnamese sentences where evidence exists" in guidance
    assert (
        "Keep JSON property names, evidence refs, identifiers, and contract enum values" in guidance
    )
