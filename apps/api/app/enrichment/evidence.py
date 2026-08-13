import uuid
from datetime import datetime
from typing import Any, Protocol

from app.models.enums import SourceType


class SuccessfulSourceAttempt(Protocol):
    id: uuid.UUID
    source_type: SourceType
    request_target: str | None
    normalized_snapshot: dict[str, Any] | None
    raw_snapshot: dict[str, Any] | None
    finished_at: datetime | None


_SOURCE_RELIABILITY = {
    SourceType.WEBSITE: "PRIMARY_OFFICIAL",
    SourceType.CAREERS: "PRIMARY_OFFICIAL",
    SourceType.LINKEDIN: "OFFICIAL_PLATFORM",
    SourceType.NEWS: "REPUTABLE_SECONDARY",
}


def build_source_snapshots(attempts: list[SuccessfulSourceAttempt]) -> list[dict[str, Any]]:
    """Package successful source attempts as traceable, non-fabricated AI evidence."""

    return [
        {
            "evidence_ref": f"source-attempt:{attempt.id}",
            "source_attempt_id": str(attempt.id),
            "source_type": attempt.source_type.value,
            "source_reliability": _SOURCE_RELIABILITY[attempt.source_type],
            "source_url": attempt.request_target,
            "observed_at": attempt.finished_at.isoformat() if attempt.finished_at else None,
            "normalized_data": attempt.normalized_snapshot or {},
            "supporting_evidence": attempt.raw_snapshot or {},
        }
        for attempt in attempts
    ]
