"""Normalize the AI budget check-constraint name after grounding migration.

Revision ID: 0004_budget_constraint
Revises: 0003_ai_grounding
Create Date: 2026-08-12
"""

from alembic import op

revision = "0004_budget_constraint"
down_revision = "0003_ai_grounding"
branch_labels = None
depends_on = None


def _drop_known_constraint_names() -> None:
    for name in (
        "assessment_budget_known",
        "assessment_budget_allowed",
        "ck_opportunity_assessments_assessment_budget_known",
        "ck_opportunity_assessments_assessment_budget_allowed",
    ):
        op.execute(
            "ALTER TABLE opportunity_assessments "
            f'DROP CONSTRAINT IF EXISTS "{name}"'
        )


def upgrade() -> None:
    _drop_known_constraint_names()
    op.create_check_constraint(
        "assessment_budget_allowed",
        "opportunity_assessments",
        "budget_signal IN ('HIGH','MEDIUM','LOW','UNKNOWN')",
    )


def downgrade() -> None:
    _drop_known_constraint_names()
    op.create_check_constraint(
        "assessment_budget_allowed",
        "opportunity_assessments",
        "budget_signal IN ('HIGH','MEDIUM','LOW','UNKNOWN')",
    )
