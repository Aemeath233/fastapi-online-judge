"""Verified email accounts and durable delivery of verification codes."""

import sqlalchemy as sa
from alembic import op

revision = "0006_email_accounts"
down_revision = "0005_ops"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email", sa.String(254), nullable=True))
    op.add_column(
        "users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_unique_constraint("users_email_key", "users", ["email"])
    op.create_table(
        "email_challenges",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("purpose", sa.String(8), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("session_id", sa.BigInteger(), nullable=False),
        sa.Column("code_mac", sa.String(64), nullable=False),
        sa.Column("reset_stamp", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("send_attempts", sa.Integer(), nullable=False),
        sa.Column("send_after", sa.DateTime(timezone=True), nullable=True),
    )
    for col in ("email", "expires_at", "send_after"):
        op.create_index(f"ix_email_challenges_{col}", "email_challenges", [col])


def downgrade() -> None:
    op.drop_table("email_challenges")
    op.drop_constraint("users_email_key", "users", type_="unique")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "email")
