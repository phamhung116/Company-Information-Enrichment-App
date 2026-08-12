from fastapi import APIRouter

from app.api.dependencies import CurrentUser, DatabaseSession
from app.api.errors import documented_errors
from app.prompts.repository import get_or_create_active_prompt
from app.prompts.schemas import PromptConfigurationResponse, PromptUpdate
from app.prompts.service import create_active_prompt_version, reset_active_prompt

router = APIRouter(prefix="/settings/opportunity-prompt", tags=["Settings"])


@router.get(
    "",
    response_model=PromptConfigurationResponse,
    responses=documented_errors(401, 500, 503),
)
async def active_opportunity_prompt(
    current_user: CurrentUser, session: DatabaseSession
) -> PromptConfigurationResponse:
    prompt = await get_or_create_active_prompt(session)
    await session.commit()
    return PromptConfigurationResponse.model_validate(prompt)


@router.put(
    "",
    response_model=PromptConfigurationResponse,
    responses=documented_errors(401, 422, 500, 503),
)
async def update_opportunity_prompt(
    payload: PromptUpdate, current_user: CurrentUser, session: DatabaseSession
) -> PromptConfigurationResponse:
    prompt = await create_active_prompt_version(
        session,
        content=payload.content,
        created_by_user_id=current_user.id,
    )
    await session.commit()
    return PromptConfigurationResponse.model_validate(prompt)


@router.post(
    "/reset",
    response_model=PromptConfigurationResponse,
    responses=documented_errors(401, 500, 503),
)
async def reset_opportunity_prompt_to_default(
    current_user: CurrentUser, session: DatabaseSession
) -> PromptConfigurationResponse:
    prompt = await reset_active_prompt(session, created_by_user_id=current_user.id)
    await session.commit()
    return PromptConfigurationResponse.model_validate(prompt)
