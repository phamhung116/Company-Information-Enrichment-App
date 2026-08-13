"""Persist grounded AI evidence and allow an unknown AI budget signal.

Revision ID: 0003_ai_grounding
Revises: 0002_prototype_prompt
Create Date: 2026-08-12
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_ai_grounding"
down_revision = "0002_prototype_prompt"
branch_labels = None
depends_on = None


def _column_exists(table_name: str, column_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(column["name"] == column_name for column in inspector.get_columns(table_name))


def _enum_has_unknown() -> bool:
    result = op.get_bind().execute(
        sa.text(
            "SELECT 1 FROM pg_enum e "
            "JOIN pg_type t ON t.oid = e.enumtypid "
            "WHERE t.typname = 'assessment_budget_signal' AND e.enumlabel = 'UNKNOWN'"
        )
    )
    return result.scalar_one_or_none() is not None


def upgrade() -> None:
    if not _enum_has_unknown():
        # PostgreSQL requires a newly added enum value to be committed before a
        # constraint can use it.
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE assessment_budget_signal ADD VALUE IF NOT EXISTS 'UNKNOWN'")

    op.execute(
        "ALTER TABLE opportunity_assessments "
        "DROP CONSTRAINT IF EXISTS assessment_budget_known"
    )
    op.execute(
        "ALTER TABLE opportunity_assessments "
        "DROP CONSTRAINT IF EXISTS assessment_budget_allowed"
    )
    op.execute(
        "ALTER TABLE opportunity_assessments "
        "DROP CONSTRAINT IF EXISTS ck_opportunity_assessments_assessment_budget_known"
    )
    op.execute(
        "ALTER TABLE opportunity_assessments "
        "DROP CONSTRAINT IF EXISTS ck_opportunity_assessments_assessment_budget_allowed"
    )
    op.create_check_constraint(
        "assessment_budget_allowed",
        "opportunity_assessments",
        "budget_signal IN ('HIGH','MEDIUM','LOW','UNKNOWN')",
    )

    if not _column_exists("opportunity_assessments", "field_evidence"):
        op.add_column(
            "opportunity_assessments",
            sa.Column(
                "field_evidence",
                postgresql.JSONB(astext_type=sa.Text()),
                nullable=False,
                server_default=sa.text("'[]'::jsonb"),
            ),
        )


def downgrade() -> None:
    if _column_exists("opportunity_assessments", "field_evidence"):
        op.drop_column("opportunity_assessments", "field_evidence")
    op.drop_constraint(
        "assessment_budget_allowed", "opportunity_assessments", type_="check"
    )
    op.create_check_constraint(
        "assessment_budget_known",
        "opportunity_assessments",
        "budget_signal IN ('HIGH','MEDIUM','LOW')",
    )
    # PostgreSQL cannot remove a single enum value safely in place. The restored check constraint
    # prevents UNKNOWN rows after downgrade while leaving the harmless type label available.
