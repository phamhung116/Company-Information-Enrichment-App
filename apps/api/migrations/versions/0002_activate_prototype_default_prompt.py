"""Activate the prototype-backed system default prompt.

Revision ID: 0002_prototype_prompt
Revises: 0001_initial
Create Date: 2026-08-12
"""

import uuid

import sqlalchemy as sa
from alembic import op

revision = "0002_prototype_prompt"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

PROTOTYPE_PROMPT_ID = uuid.UUID("00000000-0000-4000-8000-000000000002")
PROTOTYPE_PROMPT_CONTENT = (
    "Bạn là chuyên gia phát triển kinh doanh của HiLab (dịch vụ: staff augmentation, "
    "phát triển AI platform, dự án outsourcing trọn gói).\n\n"
    "Dựa trên toàn bộ dữ liệu đã enrich của công ty (ngành, quy mô, funding, "
    "tech stack, tin tuyển dụng, tín hiệu gần đây):\n"
    "1. Chấm fit score 0-100 theo tiêu chí: quy mô 20-500 nhân sự, có đội ngũ "
    "engineering, có ngân sách (funding/doanh thu), đang mở rộng.\n"
    "2. Xác định loại cơ hội phù hợp: STAFF_AUG, AI_PLATFORM, PROJECT_BASED, "
    "SOLUTION_PARTNER.\n"
    "3. Đánh giá tín hiệu ngân sách: HIGH / MEDIUM / LOW.\n"
    "4. Viết call brief ngắn gọn: nên tiếp cận thế nào, chào dịch vụ gì, với ai."
)


def upgrade() -> None:
    connection = op.get_bind()
    active = connection.execute(
        sa.text(
            "SELECT content, origin FROM prompt_configurations "
            "WHERE is_active IS TRUE FOR UPDATE"
        )
    ).mappings().one_or_none()

    # An explicit user edit remains authoritative. The corrected default is used by
    # future reset operations without silently replacing that user's active choice.
    if active is not None and active["origin"] == "USER_EDIT":
        return
    if active is not None and active["content"] == PROTOTYPE_PROMPT_CONTENT:
        return

    next_version = connection.execute(
        sa.text("SELECT COALESCE(MAX(version), 0) + 1 FROM prompt_configurations")
    ).scalar_one()
    connection.execute(
        sa.text(
            "UPDATE prompt_configurations SET is_active = FALSE WHERE is_active IS TRUE"
        )
    )
    connection.execute(
        sa.text(
            "INSERT INTO prompt_configurations "
            "(id, version, content, is_active, origin, created_by_user_id) "
            "VALUES (:id, :version, :content, TRUE, 'SYSTEM_RESET_COPY', NULL)"
        ),
        {
            "id": PROTOTYPE_PROMPT_ID,
            "version": next_version,
            "content": PROTOTYPE_PROMPT_CONTENT,
        },
    )


def downgrade() -> None:
    connection = op.get_bind()
    migrated = connection.execute(
        sa.text(
            "SELECT is_active FROM prompt_configurations "
            "WHERE id = :id FOR UPDATE"
        ),
        {"id": PROTOTYPE_PROMPT_ID},
    ).scalar_one_or_none()
    if migrated is None:
        return

    if migrated:
        connection.execute(
            sa.text("UPDATE prompt_configurations SET is_active = FALSE WHERE id = :id"),
            {"id": PROTOTYPE_PROMPT_ID},
        )
        connection.execute(
            sa.text(
                "UPDATE prompt_configurations SET is_active = TRUE WHERE id = ("
                "SELECT id FROM prompt_configurations WHERE id != :id "
                "ORDER BY version DESC LIMIT 1)"
            ),
            {"id": PROTOTYPE_PROMPT_ID},
        )
    connection.execute(
        sa.text("DELETE FROM prompt_configurations WHERE id = :id"),
        {"id": PROTOTYPE_PROMPT_ID},
    )
