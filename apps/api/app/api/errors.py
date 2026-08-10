from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import DBAPIError, OperationalError


@dataclass
class AppProblem(Exception):
    status: int
    code: str
    title: str
    detail: str
    extensions: dict[str, Any] = field(default_factory=dict)


class Problem(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: str
    title: str
    status: int
    code: str
    detail: str
    instance: str | None = None
    requestId: str


class ValidationProblem(Problem):
    errors: list[dict[str, str]]


ERROR_DESCRIPTIONS = {
    400: "The request cannot be parsed into validation input.",
    401: "A valid authenticated session is required.",
    403: "The authenticated caller lacks permission.",
    404: "The requested resource was not found.",
    409: "The operation conflicts with current state or uniqueness.",
    422: "The request contains invalid fields.",
    500: "An unexpected synchronous API error occurred.",
    503: "A required dependency is temporarily unavailable.",
}


def documented_errors(*status_codes: int) -> dict[int, dict[str, Any]]:
    return {
        status_code: {
            "description": ERROR_DESCRIPTIONS[status_code],
            "model": ValidationProblem if status_code == 422 else Problem,
        }
        for status_code in status_codes
    }


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


def problem_response(
    request: Request,
    *,
    status: int,
    code: str,
    title: str,
    detail: str,
    extensions: dict[str, Any] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"urn:company-enrichment:problem:{code.lower()}",
        "title": title,
        "status": status,
        "code": code,
        "detail": detail,
        "instance": str(request.url.path),
        "requestId": _request_id(request),
    }
    body.update(extensions or {})
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppProblem)
    async def handle_app_problem(request: Request, exc: AppProblem) -> JSONResponse:
        return problem_response(
            request,
            status=exc.status,
            code=exc.code,
            title=exc.title,
            detail=exc.detail,
            extensions=exc.extensions,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {
                "path": ".".join(str(part) for part in error["loc"]),
                "message": error["msg"],
            }
            for error in exc.errors()
        ]
        return problem_response(
            request,
            status=422,
            code="VALIDATION_ERROR",
            title="Validation error",
            detail="The request contains invalid fields.",
            extensions={"errors": errors},
        )

    @app.exception_handler(OperationalError)
    @app.exception_handler(DBAPIError)
    async def handle_database_unavailable(request: Request, exc: Exception) -> JSONResponse:
        return problem_response(
            request,
            status=503,
            code="DATABASE_UNAVAILABLE",
            title="Service unavailable",
            detail="The required database is temporarily unavailable.",
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        return problem_response(
            request,
            status=500,
            code="INTERNAL_ERROR",
            title="Internal server error",
            detail="The request could not be completed.",
        )
