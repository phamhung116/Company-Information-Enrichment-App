import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ImportRowClassification, ImportStatus


def to_camel(value: str) -> str:
    head, *tail = value.split("_")
    return head + "".join(part.capitalize() for part in tail)


class ImportApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class ImportRowResponse(ImportApiModel):
    row_number: int = Field(ge=2)
    classification: ImportRowClassification
    values: dict[str, Any]
    messages: list[str]
    existing_company_id: uuid.UUID | None = None


class ImportPreviewResponse(ImportApiModel):
    id: uuid.UUID
    status: ImportStatus
    valid_count: int
    invalid_count: int
    duplicate_count: int
    imported_count: int
    rows: list[ImportRowResponse]
