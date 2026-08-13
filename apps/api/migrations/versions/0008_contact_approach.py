"""Add AI-generated contact approach guidance.

Revision ID: 0008_contact_approach
Revises: 0007_source_targets
Create Date: 2026-08-13
"""

import sqlalchemy as sa
from alembic import op

revision = "0008_contact_approach"
down_revision = "0007_source_targets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("contacts")}
    if "approach_hint" not in columns:
        op.add_column("contacts", sa.Column("approach_hint", sa.Text(), nullable=True))
    if "approach_analysis_attempt_id" not in columns:
        op.add_column(
            "contacts",
            sa.Column("approach_analysis_attempt_id", sa.Uuid(), nullable=True),
        )
    foreign_key_columns = {
        tuple(foreign_key["constrained_columns"])
        for foreign_key in inspector.get_foreign_keys("contacts")
    }
    if ("approach_analysis_attempt_id",) not in foreign_key_columns:
        op.create_foreign_key(
            "fk_contacts_approach_analysis_attempt_id_analysis_attempts",
            "contacts",
            "analysis_attempts",
            ["approach_analysis_attempt_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    op.drop_constraint(
        "fk_contacts_approach_analysis_attempt_id_analysis_attempts",
        "contacts",
        type_="foreignkey",
    )
    op.drop_column("contacts", "approach_analysis_attempt_id")
    op.drop_column("contacts", "approach_hint")
