"""Private practice lists and favorites."""

import sqlalchemy as sa
from alembic import op

revision = "0009_study_lists"
down_revision = "0008_problem_solutions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "study_lists",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "owner_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(40), nullable=False),
        sa.UniqueConstraint("owner_id", "name", name="uq_study_list_owner_name"),
    )
    op.create_table(
        "study_list_entries",
        sa.Column(
            "list_id",
            sa.BigInteger(),
            sa.ForeignKey("study_lists.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "problem_id",
            sa.BigInteger(),
            sa.ForeignKey("problems.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_study_list_entries_order", "study_list_entries", ["list_id", "added_at", "problem_id"]
    )


def downgrade() -> None:
    op.drop_table("study_list_entries")
    op.drop_table("study_lists")
