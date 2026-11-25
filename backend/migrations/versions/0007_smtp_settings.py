"""Site-managed SMTP configuration."""

import sqlalchemy as sa
from alembic import op

revision = "0007_smtp_settings"
down_revision = "0006_email_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "smtp_settings",
        sa.Column("id", sa.SmallInteger(), primary_key=True, autoincrement=False),
        sa.Column("encrypted_config", sa.LargeBinary(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("smtp_settings")
