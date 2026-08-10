from fastapi import APIRouter, Cookie, Response, status
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import CurrentUser, DatabaseSession
from app.api.errors import AppProblem, documented_errors
from app.auth.schemas import AuthCredentials, UserResponse
from app.auth.service import authenticate, register_user, revoke_session
from app.infrastructure.settings import get_settings

router = APIRouter(prefix="/auth", tags=["Authentication"])


def set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/api/v1",
    )


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    responses=documented_errors(409, 422, 500, 503),
)
async def register(
    credentials: AuthCredentials, response: Response, session: DatabaseSession
) -> UserResponse:
    try:
        user, token = await register_user(
            session, email=str(credentials.email), password=credentials.password
        )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppProblem(
            409, "EMAIL_EXISTS", "Conflict", "This email is already registered."
        ) from None
    set_session_cookie(response, token)
    return UserResponse.model_validate(user)


@router.post("/login", response_model=UserResponse, responses=documented_errors(401, 422, 500, 503))
async def login(
    credentials: AuthCredentials, response: Response, session: DatabaseSession
) -> UserResponse:
    user, token = await authenticate(
        session, email=str(credentials.email), password=credentials.password
    )
    await session.commit()
    set_session_cookie(response, token)
    return UserResponse.model_validate(user)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=documented_errors(401, 500, 503),
)
async def logout(
    current_user: CurrentUser,
    session: DatabaseSession,
    session_token: str | None = Cookie(alias=get_settings().session_cookie_name, default=None),
) -> Response:
    if session_token:
        await revoke_session(session, token=session_token)
        await session.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(get_settings().session_cookie_name, path="/api/v1")
    return response


@router.get("/me", response_model=UserResponse, responses=documented_errors(401, 500, 503))
async def me(current_user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(current_user)
