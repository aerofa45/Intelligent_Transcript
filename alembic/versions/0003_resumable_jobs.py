"""Persist resumable transcript job progress.

Revision ID: 0003_resumable_jobs
Revises: 0002_skip_unavailable
"""

import sqlalchemy as sa

from alembic import op

revision = "0003_resumable_jobs"
down_revision = "0002_skip_unavailable"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "processing_jobs",
        sa.Column("current_position", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "processing_jobs",
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "processing_jobs",
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("processing_jobs", "next_retry_at")
    op.drop_column("processing_jobs", "retry_count")
    op.drop_column("processing_jobs", "current_position")
