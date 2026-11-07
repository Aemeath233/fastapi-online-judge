"""P5 比赛表与 SE 确认字段

Revision ID: 0004_contests
Revises: 0003_judge_pipeline
Create Date: 2026-11-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_contests"
down_revision: str | None = "0003_judge_pipeline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "contests",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("description_md", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("registration_open_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("registration_close_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("penalty_seconds", sa.Integer(), nullable=False, server_default="1200"),
        sa.Column("allowed_languages", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_contests_status_start", "contests", ["status", "start_at"])

    op.create_table(
        "contest_problems",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("contest_id", sa.BigInteger(), nullable=False),
        sa.Column("problem_id", sa.BigInteger(), nullable=False),
        sa.Column("problem_version_id", sa.BigInteger(), nullable=False),
        sa.Column("label", sa.String(length=8), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["contest_id"], ["contests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["problem_id"], ["problems.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["problem_version_id"], ["problem_versions.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("contest_id", "label", name="uq_contest_problem_label"),
        sa.UniqueConstraint("contest_id", "ordinal", name="uq_contest_problem_ordinal"),
    )
    op.create_index("ix_contest_problems_contest_id", "contest_problems", ["contest_id"])

    op.create_table(
        "contest_registrations",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("contest_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column(
            "registered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["contest_id"], ["contests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("contest_id", "user_id", name="uq_contest_registration_user"),
    )
    op.create_index("ix_contest_registrations_contest_id", "contest_registrations", ["contest_id"])
    op.create_index("ix_contest_registrations_user_id", "contest_registrations", ["user_id"])

    op.add_column(
        "judge_runs", sa.Column("se_acknowledged_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("judge_runs", sa.Column("se_acknowledged_by", sa.BigInteger(), nullable=True))
    op.add_column(
        "judge_runs",
        sa.Column("se_acknowledgement_reason", sa.String(length=200), nullable=True),
    )
    op.create_foreign_key(
        "fk_judge_runs_se_acknowledged_by",
        "judge_runs",
        "users",
        ["se_acknowledged_by"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_judge_runs_se_acknowledged_by", "judge_runs", type_="foreignkey")
    op.drop_column("judge_runs", "se_acknowledgement_reason")
    op.drop_column("judge_runs", "se_acknowledged_by")
    op.drop_column("judge_runs", "se_acknowledged_at")

    op.drop_index("ix_contest_registrations_user_id", table_name="contest_registrations")
    op.drop_index("ix_contest_registrations_contest_id", table_name="contest_registrations")
    op.drop_table("contest_registrations")

    op.drop_index("ix_contest_problems_contest_id", table_name="contest_problems")
    op.drop_table("contest_problems")

    op.drop_index("ix_contests_status_start", table_name="contests")
    op.drop_table("contests")
