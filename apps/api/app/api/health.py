from fastapi import APIRouter

from app.api.errors import AppProblem, documented_errors
from app.infrastructure.db import database_is_ready

router = APIRouter(tags=["Health"])


@router.get("/health/ready", responses=documented_errors(500, 503))
async def readiness() -> dict:
    ready = await database_is_ready()
    if not ready:
        raise AppProblem(
            503,
            "DATABASE_UNAVAILABLE",
            "Service unavailable",
            "The required database is temporarily unavailable.",
        )
    return {"status": "ready", "checks": {"database": "ready"}}
