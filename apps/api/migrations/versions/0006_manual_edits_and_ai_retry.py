"""Add manual provenance and current-data AI retry jobs.

Revision ID: 0006_manual_ai_retry
Revises: 0005_llm_recovery
Create Date: 2026-08-13
"""

from alembic import op

revision = "0006_manual_ai_retry"
down_revision = "0005_llm_recovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE data_origin ADD VALUE IF NOT EXISTS 'MANUAL'")
        op.execute("ALTER TYPE provenance_origin ADD VALUE IF NOT EXISTS 'MANUAL'")
        op.execute("ALTER TYPE job_type ADD VALUE IF NOT EXISTS 'AI_RETRY'")

    op.drop_constraint(
        op.f("ck_companies_budget_origin_imported_or_ai"), "companies", type_="check"
    )
    op.create_check_constraint(
        "budget_origin_imported_or_ai",
        "companies",
        "budget_signal_origin IS NULL OR "
        "budget_signal_origin IN ('IMPORTED','AI','MANUAL')",
    )
    op.drop_constraint(
        op.f("ck_enrichment_jobs_job_parent_matches_type"),
        "enrichment_jobs",
        type_="check",
    )
    op.create_check_constraint(
        "job_parent_matches_type",
        "enrichment_jobs",
        "(job_type = 'INITIAL' AND parent_job_id IS NULL) OR "
        "(job_type IN ('SOURCE_RETRY','AI_RETRY') AND parent_job_id IS NOT NULL)",
    )


def downgrade() -> None:
    # PostgreSQL enum values are intentionally retained for a safe downgrade.
    op.drop_constraint(
        op.f("ck_enrichment_jobs_job_parent_matches_type"),
        "enrichment_jobs",
        type_="check",
    )
    op.create_check_constraint(
        "job_parent_matches_type",
        "enrichment_jobs",
        "(job_type = 'INITIAL' AND parent_job_id IS NULL) OR "
        "(job_type = 'SOURCE_RETRY' AND parent_job_id IS NOT NULL)",
    )
    op.drop_constraint(
        op.f("ck_companies_budget_origin_imported_or_ai"), "companies", type_="check"
    )
    op.create_check_constraint(
        "budget_origin_imported_or_ai",
        "companies",
        "budget_signal_origin IS NULL OR budget_signal_origin IN ('IMPORTED','AI')",
    )
