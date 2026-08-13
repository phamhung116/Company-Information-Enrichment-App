"""Add LLM_RECOVERY to provenance_origin enum.

Revision ID: 0005_llm_recovery
Revises: 0004_budget_constraint
Create Date: 2026-08-13
"""

from alembic import op

revision = "0005_llm_recovery"
down_revision = "0004_budget_constraint"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TYPE provenance_origin ADD VALUE IF NOT EXISTS 'LLM_RECOVERY'"
    )


def downgrade() -> None:
    # PostgreSQL does not support removing enum values safely in place.
    pass
