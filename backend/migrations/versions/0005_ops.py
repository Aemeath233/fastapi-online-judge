"""P6 运维：受限批量重判批次与逐项结果

Revision ID: 0005_ops
Revises: 0004_contests
Create Date: 2026-11-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_ops"
down_revision: str | None = "0004_contests"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rejudge_batches",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("actor_id", sa.BigInteger(), nullable=True),
        sa.Column("reason", sa.String(length=200), nullable=True),
        sa.Column("total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("succeeded", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="running"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rejudge_batches_actor_id", "rejudge_batches", ["actor_id"])
    op.create_index("ix_rejudge_batches_created_at", "rejudge_batches", ["created_at"])

    op.create_table(
        "rejudge_batch_items",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("batch_id", sa.BigInteger(), nullable=False),
        sa.Column("submission_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("run_id", sa.BigInteger(), nullable=True),
        sa.Column("generation", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(["batch_id"], ["rejudge_batches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("batch_id", "submission_id", name="uq_rejudge_batch_item"),
    )
    op.create_index("ix_rejudge_batch_items_batch", "rejudge_batch_items", ["batch_id", "id"])


def downgrade() -> None:
    op.drop_index("ix_rejudge_batch_items_batch", table_name="rejudge_batch_items")
    op.drop_table("rejudge_batch_items")
    op.drop_index("ix_rejudge_batches_created_at", table_name="rejudge_batches")
    op.drop_index("ix_rejudge_batches_actor_id", table_name="rejudge_batches")
    op.drop_table("rejudge_batches")
