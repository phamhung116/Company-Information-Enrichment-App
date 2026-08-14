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

_MAX_EVIDENCE_DEPTH = 6
_MAX_DICT_ITEMS = 80
_MAX_LIST_ITEMS = 30
_MAX_STRING_CHARS = 4_000
_MAX_RECOVERY_TEXT_CHARS = 16_000


def _compact_for_analysis(value: Any, *, key: str | None = None, depth: int = 0) -> Any:
    """Bound provider payload size without mutating the auditable stored snapshot."""
    if depth >= _MAX_EVIDENCE_DEPTH:
        return None
    if isinstance(value, str):
        limit = _MAX_RECOVERY_TEXT_CHARS if key == "recovery_text" else _MAX_STRING_CHARS
        return value if len(value) <= limit else f"{value[:limit]}… [đã rút gọn]"
    if isinstance(value, dict):
        return {
            str(item_key): _compact_for_analysis(
                item_value,
                key=str(item_key),
                depth=depth + 1,
            )
            for item_key, item_value in list(value.items())[:_MAX_DICT_ITEMS]
        }
    if isinstance(value, (list, tuple)):
        return [
            _compact_for_analysis(item, key=key, depth=depth + 1)
            for item in list(value)[:_MAX_LIST_ITEMS]
        ]
    return value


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
            "normalized_data": _compact_for_analysis(attempt.normalized_snapshot or {}),
            "supporting_evidence": _compact_for_analysis(attempt.raw_snapshot or {}),
        }
        for attempt in attempts
    ]
