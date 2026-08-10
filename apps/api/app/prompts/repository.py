from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import PromptOrigin
from app.models.tables import PromptConfiguration
from app.prompts.default import SYSTEM_DEFAULT_PROMPT


async def get_or_create_active_prompt(session: AsyncSession) -> PromptConfiguration:
    prompt = await session.scalar(
        select(PromptConfiguration).where(PromptConfiguration.is_active.is_(True)).with_for_update()
    )
    if prompt is not None:
        return prompt

    prompt = PromptConfiguration(
        version=1,
        content=SYSTEM_DEFAULT_PROMPT,
        is_active=True,
        origin=PromptOrigin.SYSTEM_SEED,
    )
    session.add(prompt)
    await session.flush()
    return prompt
