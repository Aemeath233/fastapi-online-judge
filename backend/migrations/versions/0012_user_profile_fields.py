"""Add extended user profile fields and default language preference."""

import sqlalchemy as sa
from alembic import op

revision = "0012_user_profile_fields"
down_revision = "0011_featured_lists_attachments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("bio", sa.String(160), nullable=True))
    op.add_column("users", sa.Column("organization", sa.String(64), nullable=True))
    op.add_column("users", sa.Column("website", sa.String(200), nullable=True))
    op.add_column("users", sa.Column("default_language", sa.String(32), nullable=True))
    op.add_column("users", sa.Column("avatar_color", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "avatar_color")
    op.drop_column("users", "default_language")
    op.drop_column("users", "website")
    op.drop_column("users", "organization")
    op.drop_column("users", "bio")
