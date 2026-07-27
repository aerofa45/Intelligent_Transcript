"""Track whether unavailable transcripts should be skipped.

Revision ID: 0002_skip_unavailable
Revises: 0001_initial
"""

import sqlalchemy as sa

from alembic import op

revision = "0002_skip_unavailable"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "processing_jobs",
        sa.Column("skip_unavailable", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("processing_jobs", "skip_unavailable")
