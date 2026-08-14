import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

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


class ImportConfirmRequest(ImportApiModel):
    selected_row_numbers: list[int] = Field(
        min_length=1,
        max_length=10_000,
        json_schema_extra={"uniqueItems": True},
    )

    @field_validator("selected_row_numbers")
    @classmethod
    def unique_row_numbers(cls, value: list[int]) -> list[int]:
        if len(value) != len(set(value)):
            raise ValueError("Mỗi số dòng chỉ được chọn một lần.")
        if any(row_number < 2 for row_number in value):
            raise ValueError("Số dòng CSV phải từ 2 trở lên.")
        return value
