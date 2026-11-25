"""Public practice problem solutions."""

import sqlalchemy as sa
from alembic import op

revision = "0008_problem_solutions"
down_revision = "0007_smtp_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "problem_solutions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "problem_id",
            sa.BigInteger(),
            sa.ForeignKey("problems.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "author_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("body_md", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("problem_id", "author_id", name="uq_problem_solution_author"),
    )
    op.create_index("ix_problem_solutions_problem_id", "problem_solutions", ["problem_id", "id"])


def downgrade() -> None:
    op.drop_table("problem_solutions")
