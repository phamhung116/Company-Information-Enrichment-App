"""Create the initial Company Enrichment schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-08-11
"""

import uuid

from alembic import op

from app.models import Base
from app.models.enums import PromptOrigin
from app.models.tables import PromptConfiguration

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

INITIAL_PROMPT_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
INITIAL_PROMPT_CONTENT = """Analyze the supplied company evidence for HiLab sales opportunities.
Return only JSON matching the configured opportunity-analysis schema. Do not invent facts that are
not supported by the supplied evidence."""


def upgrade() -> None:
    # This is the greenfield baseline. Metadata is version-pinned by this revision and
    # subsequent changes must use explicit incremental migrations.
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=False)
    op.bulk_insert(
        PromptConfiguration.__table__,
        [
            {
                "id": INITIAL_PROMPT_ID,
                "version": 1,
                "content": INITIAL_PROMPT_CONTENT,
                "is_active": True,
                "origin": PromptOrigin.SYSTEM_SEED,
                "created_by_user_id": None,
            }
        ],
    )


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind(), checkfirst=False)
