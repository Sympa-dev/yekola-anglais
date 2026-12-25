"""Persist PDF import processing options.

Revision ID: 20261225_0003
Revises: c1fa262f5aa5
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261225_0003"
down_revision: str | None = "c1fa262f5aa5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "pdf_import_jobs",
        sa.Column("auto_structure", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.add_column(
        "pdf_import_jobs",
        sa.Column("processing_started_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("pdf_import_jobs", "processing_started_at")
    op.drop_column("pdf_import_jobs", "auto_structure")
