"""Add Practice and Certification domain tables.

Revision ID: 20261225_0005
Revises: 20261225_0004
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261225_0005"
down_revision: str | None = "20261225_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "certification_programs",
        sa.Column("slug", sa.String(160), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("level", sa.String(10), nullable=False),
        sa.Column("passing_score_pct", sa.Integer(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("attempt_limit", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_certification_programs_slug", "certification_programs", ["slug"], unique=True
    )
    op.create_index(
        "ix_certification_programs_status_level",
        "certification_programs",
        ["status", "level"],
    )

    op.create_table(
        "certificate_number_counters",
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("last_value", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("year"),
    )
    op.create_table(
        "certification_attempts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("program_id", sa.Uuid(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("percentage", sa.Integer(), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["program_id"], ["certification_programs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_certification_attempts_user_program",
        "certification_attempts",
        ["user_id", "program_id"],
    )
    op.create_index(
        "ix_certification_attempts_program_submitted",
        "certification_attempts",
        ["program_id", "submitted_at"],
    )

    op.create_table(
        "certificates",
        sa.Column("certificate_number", sa.String(32), nullable=False),
        sa.Column("number_year", sa.Integer(), nullable=False),
        sa.Column("number_sequence", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("program_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["attempt_id"], ["certification_attempts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["program_id"], ["certification_programs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["revoked_by"], ["profiles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("attempt_id"),
        sa.UniqueConstraint("certificate_number", name="uq_certificates_number"),
        sa.UniqueConstraint("user_id", "program_id", name="uq_certificates_user_program"),
    )
    op.create_index("ix_certificates_program", "certificates", ["program_id"])

    op.create_table(
        "flashcards",
        sa.Column("level", sa.String(10), nullable=False),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("front", sa.Text(), nullable=False),
        sa.Column("back", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_flashcards_status_level_category",
        "flashcards",
        ["status", "level", "category"],
    )
    op.create_table(
        "practice_questions",
        sa.Column("level", sa.String(10), nullable=False),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("skill", sa.String(64), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("correct_index", sa.Integer(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_practice_questions_status_level_skill",
        "practice_questions",
        ["status", "level", "skill"],
    )
    op.create_table(
        "practice_attempts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("question_count", sa.Integer(), nullable=False),
        sa.Column("correct_count", sa.Integer(), nullable=False),
        sa.Column("percentage", sa.Integer(), nullable=False),
        sa.Column("results", sa.JSON(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_practice_attempts_user_submitted",
        "practice_attempts",
        ["user_id", "submitted_at"],
    )
    op.create_foreign_key(
        "fk_quiz_questions_certification_program_id",
        "quiz_questions",
        "certification_programs",
        ["certification_program_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_quiz_questions_certification_program_id", "quiz_questions", type_="foreignkey"
    )
    op.drop_index("ix_practice_attempts_user_submitted", table_name="practice_attempts")
    op.drop_table("practice_attempts")
    op.drop_index("ix_practice_questions_status_level_skill", table_name="practice_questions")
    op.drop_table("practice_questions")
    op.drop_index("ix_flashcards_status_level_category", table_name="flashcards")
    op.drop_table("flashcards")
    op.drop_index("ix_certificates_program", table_name="certificates")
    op.drop_table("certificates")
    op.drop_index(
        "ix_certification_attempts_program_submitted", table_name="certification_attempts"
    )
    op.drop_index("ix_certification_attempts_user_program", table_name="certification_attempts")
    op.drop_table("certification_attempts")
    op.drop_table("certificate_number_counters")
    op.drop_index("ix_certification_programs_status_level", table_name="certification_programs")
    op.drop_index("ix_certification_programs_slug", table_name="certification_programs")
    op.drop_table("certification_programs")
