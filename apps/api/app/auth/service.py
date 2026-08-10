import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import AppProblem
from app.infrastructure.settings import get_settings
from app.models.tables import Session, User

password_hasher = PasswordHasher()


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def register_user(session: AsyncSession, *, email: str, password: str) -> tuple[User, str]:
    normalized_email = normalize_email(email)
    existing = await session.scalar(select(User.id).where(User.email == normalized_email))
    if existing is not None:
        raise AppProblem(409, "EMAIL_EXISTS", "Conflict", "This email is already registered.")

    user = User(email=normalized_email, password_hash=password_hasher.hash(password))
    session.add(user)
    await session.flush()
    token = await create_session(session, user_id=user.id)
    return user, token


async def authenticate(session: AsyncSession, *, email: str, password: str) -> tuple[User, str]:
    user = await session.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        raise AppProblem(401, "INVALID_CREDENTIALS", "Unauthorized", "Invalid credentials.")
    try:
        password_hasher.verify(user.password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        raise AppProblem(
            401, "INVALID_CREDENTIALS", "Unauthorized", "Invalid credentials."
        ) from None

    if password_hasher.check_needs_rehash(user.password_hash):
        user.password_hash = password_hasher.hash(password)
    token = await create_session(session, user_id=user.id)
    return user, token


async def create_session(session: AsyncSession, *, user_id: uuid.UUID) -> str:
    settings = get_settings()
    token = secrets.token_urlsafe(32)
    session.add(
        Session(
            user_id=user_id,
            token_hash=hash_session_token(token),
            expires_at=datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours),
        )
    )
    await session.flush()
    return token


async def revoke_session(session: AsyncSession, *, token: str) -> None:
    await session.execute(
        update(Session)
        .where(Session.token_hash == hash_session_token(token), Session.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
