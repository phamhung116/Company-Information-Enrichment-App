from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import PromptOrigin
from app.models.tables import PromptConfiguration
from app.prompts.default import SYSTEM_DEFAULT_PROMPT
from app.prompts.repository import get_or_create_active_prompt


async def create_active_prompt_version(
    session: AsyncSession,
    *,
    content: str,
    created_by_user_id,
    origin: PromptOrigin = PromptOrigin.USER_EDIT,
) -> PromptConfiguration:
    active_prompt = await get_or_create_active_prompt(session)
    active_prompt.is_active = False

    prompt = PromptConfiguration(
        version=active_prompt.version + 1,
        content=content,
        is_active=True,
        origin=origin,
        created_by_user_id=created_by_user_id,
    )
    session.add(prompt)
    await session.flush()
    await session.refresh(prompt)
    return prompt


async def reset_active_prompt(
    session: AsyncSession, *, created_by_user_id
) -> PromptConfiguration:
    return await create_active_prompt_version(
        session,
        content=SYSTEM_DEFAULT_PROMPT,
        created_by_user_id=created_by_user_id,
        origin=PromptOrigin.SYSTEM_RESET_COPY,
    )
