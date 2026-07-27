"""Add composite indexes for paginated tenant reads.

Revision ID: 0004_scaling_indexes
Revises: 0003_resumable_jobs
"""

from alembic import op

revision = "0004_scaling_indexes"
down_revision = "0003_resumable_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_collections_owner_created",
        "collections",
        ["owner_id", "created_at"],
    )
    op.create_index(
        "ix_videos_collection_position",
        "videos",
        ["collection_id", "position"],
    )
    op.create_index(
        "ix_jobs_collection_created",
        "processing_jobs",
        ["collection_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_jobs_collection_created", table_name="processing_jobs")
    op.drop_index("ix_videos_collection_position", table_name="videos")
    op.drop_index("ix_collections_owner_created", table_name="collections")
