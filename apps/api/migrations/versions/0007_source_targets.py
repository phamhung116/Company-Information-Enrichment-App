"""Add editable crawl source targets.

Revision ID: 0007_source_targets
Revises: 0006_manual_ai_retry
Create Date: 2026-08-13
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007_source_targets"
down_revision = "0006_manual_ai_retry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("companies")}
    if "source_targets" not in columns:
        op.add_column(
            "companies",
            sa.Column(
                "source_targets",
                postgresql.JSONB(astext_type=sa.Text()),
                server_default=sa.text("'{}'::jsonb"),
                nullable=False,
            ),
        )
    constraints = {
        constraint["name"] for constraint in inspector.get_check_constraints("companies")
    }
    if "ck_companies_source_targets_object" not in constraints:
        op.create_check_constraint(
            "source_targets_object",
            "companies",
            "jsonb_typeof(source_targets) = 'object'",
        )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_companies_source_targets_object"), "companies", type_="check"
    )
    op.drop_column("companies", "source_targets")
