"""Add curated problem lists and immutable statement attachments."""

import sqlalchemy as sa
from alembic import op

revision = "0011_featured_lists_attachments"
down_revision = "0010_java21"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "featured_lists",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("name", sa.String(40), nullable=False, unique=True),
    )
    op.create_table(
        "featured_list_entries",
        sa.Column(
            "list_id",
            sa.BigInteger(),
            sa.ForeignKey("featured_lists.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "problem_id",
            sa.BigInteger(),
            sa.ForeignKey("problems.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index("ix_featured_list_entries_problem", "featured_list_entries", ["problem_id"])
    op.create_table(
        "attachment_blobs",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
    )
    op.create_table(
        "version_attachments",
        sa.Column(
            "version_id",
            sa.BigInteger(),
            sa.ForeignKey("problem_versions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("filename", sa.String(80), primary_key=True),
        sa.Column(
            "digest", sa.String(64), sa.ForeignKey("attachment_blobs.digest"), nullable=False
        ),
        sa.Column("image_type", sa.String(16), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("version_attachments")
    op.drop_table("attachment_blobs")
    op.drop_table("featured_list_entries")
    op.drop_table("featured_lists")
