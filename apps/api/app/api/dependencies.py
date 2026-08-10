from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends
from fastapi.security import APIKeyCookie
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import AppProblem
from app.auth.service import hash_session_token
from app.infrastructure.db import get_db
from app.infrastructure.settings import get_settings
from app.models.tables import Session, User

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]
session_cookie_scheme = APIKeyCookie(
    name=get_settings().session_cookie_name,
    scheme_name="SessionCookie",
    auto_error=False,
)


async def get_current_user(
    session: DatabaseSession,
    session_token: Annotated[str | None, Depends(session_cookie_scheme)],
) -> User:
    if not session_token:
        raise AppProblem(401, "AUTH_REQUIRED", "Unauthorized", "A valid session is required.")

    statement = (
        select(User)
        .join(Session, Session.user_id == User.id)
        .where(
            Session.token_hash == hash_session_token(session_token),
            Session.revoked_at.is_(None),
            Session.expires_at > datetime.now(UTC),
        )
    )
    user = await session.scalar(statement)
    if user is None:
        raise AppProblem(401, "AUTH_REQUIRED", "Unauthorized", "A valid session is required.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
