import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class AuthCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(
        json_schema_extra={"pattern": r"^[^@]+@hilab\.asia$"}
    )
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def require_hilab_email(cls, value: EmailStr) -> EmailStr:
        domain = str(value).rsplit("@", 1)[-1].casefold()
        if domain != "hilab.asia":
            raise ValueError("Email must use the @hilab.asia domain")
        return value


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr = Field(
        json_schema_extra={"pattern": r"^[^@]+@hilab\.asia$"}
    )
    created_at: datetime = Field(serialization_alias="createdAt")
