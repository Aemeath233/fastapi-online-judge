"""判题表：language_profiles、submissions、judge_runs、judge_case_results、outbox_events

Revision ID: 0003_judge_pipeline
Revises: 0002_problems_test_data
Create Date: 2026-11-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_judge_pipeline"
down_revision: str | None = "0002_problems_test_data"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CPP_DEFAULTS = {
    "cpu_ms": 1000,
    "wall_ms": 3000,
    "memory_bytes": 268435456,
    "output_bytes": 4194304,
}
_PY_DEFAULTS = dict(_CPP_DEFAULTS)


def upgrade() -> None:
    op.create_table(
        "language_profiles",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("language_key", sa.String(length=32), nullable=False),
        sa.Column("display_name", sa.String(length=64), nullable=False),
        sa.Column("profile_version", sa.String(length=32), nullable=False),
        sa.Column("environment_version", sa.String(length=120), nullable=False),
        sa.Column("source_filename", sa.String(length=64), nullable=False),
        sa.Column("artifact_name", sa.String(length=64), nullable=True),
        sa.Column("compile_argv", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("run_argv", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("defaults", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source_max_bytes", sa.Integer(), nullable=False, server_default="65536"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("language_key", name="uq_language_profiles_key"),
    )
    op.bulk_insert(
        sa.table(
            "language_profiles",
            sa.Column("language_key", sa.String()),
            sa.Column("display_name", sa.String()),
            sa.Column("profile_version", sa.String()),
            sa.Column("environment_version", sa.String()),
            sa.Column("source_filename", sa.String()),
            sa.Column("artifact_name", sa.String()),
            sa.Column("compile_argv", postgresql.JSONB()),
            sa.Column("run_argv", postgresql.JSONB()),
            sa.Column("defaults", postgresql.JSONB()),
            sa.Column("source_max_bytes", sa.Integer()),
            sa.Column("enabled", sa.Boolean()),
        ),
        [
            {
                "language_key": "cpp17",
                "display_name": "C++17",
                "profile_version": "cpp17-gcc13-v1",
                "environment_version": "g++ 13.3.0",
                "source_filename": "main.cpp",
                "artifact_name": "main",
                "compile_argv": [
                    "/usr/bin/g++",
                    "main.cpp",
                    "-std=c++17",
                    "-O2",
                    "-pipe",
                    "-o",
                    "main",
                ],
                "run_argv": ["/w/main"],
                "defaults": _CPP_DEFAULTS,
                "source_max_bytes": 65536,
                "enabled": True,
            },
            {
                "language_key": "python3",
                "display_name": "Python 3",
                "profile_version": "python3-312-v1",
                "environment_version": "Python 3.12.3",
                "source_filename": "main.py",
                "artifact_name": None,
                "compile_argv": ["/usr/bin/python3", "-m", "py_compile", "main.py"],
                "run_argv": ["/usr/bin/python3", "main.py"],
                "defaults": _PY_DEFAULTS,
                "source_max_bytes": 65536,
                "enabled": True,
            },
        ],
    )

    op.create_table(
        "submissions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("problem_id", sa.BigInteger(), nullable=False),
        sa.Column("problem_version_id", sa.BigInteger(), nullable=False),
        sa.Column("language_profile_id", sa.BigInteger(), nullable=False),
        sa.Column("source_code", sa.Text(), nullable=False),
        sa.Column("context", sa.String(length=16), nullable=False, server_default="practice"),
        sa.Column("scope", sa.String(length=32), nullable=False, server_default="submit.practice"),
        sa.Column("contest_id", sa.BigInteger(), nullable=True),
        sa.Column("contest_problem_id", sa.BigInteger(), nullable=True),
        sa.Column("is_official", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("current_run_id", sa.BigInteger(), nullable=True),
        sa.Column("effective_run_id", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["problem_id"], ["problems.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["problem_version_id"], ["problem_versions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["language_profile_id"], ["language_profiles.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "scope", "idempotency_key", name="uq_submissions_idempotency"
        ),
    )
    op.create_index("ix_submissions_user_id", "submissions", ["user_id"])
    op.create_index("ix_submissions_user_time", "submissions", ["user_id", "submitted_at", "id"])
    op.create_index(
        "ix_submissions_problem_time", "submissions", ["problem_id", "submitted_at", "id"]
    )

    op.create_table(
        "judge_runs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("submission_id", sa.BigInteger(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("problem_version_id", sa.BigInteger(), nullable=False),
        sa.Column("language_profile_id", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False, server_default="QUEUED"),
        sa.Column("verdict", sa.String(length=16), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempt_token", sa.String(length=64), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "queued_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("max_cpu_ms", sa.Integer(), nullable=True),
        sa.Column("max_memory_bytes", sa.BigInteger(), nullable=True),
        sa.Column("total_cpu_ms", sa.Integer(), nullable=True),
        sa.Column("compile_log", sa.Text(), nullable=True),
        sa.Column(
            "compile_log_truncated",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("internal_error_code", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["submission_id"], ["submissions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["problem_version_id"], ["problem_versions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["language_profile_id"], ["language_profiles.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("submission_id", "generation", name="uq_judge_runs_generation"),
    )
    op.create_index("ix_judge_runs_submission_id", "judge_runs", ["submission_id"])
    op.create_index("ix_judge_runs_state_lease", "judge_runs", ["state", "lease_expires_at"])

    op.create_foreign_key(
        "fk_submissions_current_run",
        "submissions",
        "judge_runs",
        ["current_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_submissions_effective_run",
        "submissions",
        "judge_runs",
        ["effective_run_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "judge_case_results",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.BigInteger(), nullable=False),
        sa.Column("attempt_token", sa.String(length=64), nullable=False),
        sa.Column("test_case_id", sa.BigInteger(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("verdict", sa.String(length=16), nullable=True),
        sa.Column("cpu_ms", sa.Integer(), nullable=True),
        sa.Column("wall_ms", sa.Integer(), nullable=True),
        sa.Column("memory_bytes", sa.BigInteger(), nullable=True),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("signal", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["judge_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["test_case_id"], ["test_cases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "test_case_id", name="uq_judge_case_results_case"),
    )
    op.create_index("ix_judge_case_results_run_id", "judge_case_results", ["run_id"])

    op.create_table(
        "outbox_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.BigInteger(), nullable=False),
        sa.Column("dispatch_seq", sa.Integer(), nullable=False),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("claimed_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claim_token", sa.String(length=64), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["judge_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "dispatch_seq", name="uq_outbox_run_seq"),
    )
    op.create_index("ix_outbox_events_run_id", "outbox_events", ["run_id"])
    op.create_index(
        "ix_outbox_pending",
        "outbox_events",
        ["available_at"],
        postgresql_where=sa.text("published_at IS NULL"),
    )

    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("scope", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("response", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "scope", "idempotency_key", name="uq_idempotency_records_key"
        ),
    )


def downgrade() -> None:
    op.drop_table("idempotency_records")
    op.drop_index("ix_outbox_pending", table_name="outbox_events")
    op.drop_index("ix_outbox_events_run_id", table_name="outbox_events")
    op.drop_table("outbox_events")

    op.drop_index("ix_judge_case_results_run_id", table_name="judge_case_results")
    op.drop_table("judge_case_results")

    op.drop_constraint("fk_submissions_effective_run", "submissions", type_="foreignkey")
    op.drop_constraint("fk_submissions_current_run", "submissions", type_="foreignkey")
    op.drop_index("ix_judge_runs_state_lease", table_name="judge_runs")
    op.drop_index("ix_judge_runs_submission_id", table_name="judge_runs")
    op.drop_table("judge_runs")

    op.drop_index("ix_submissions_problem_time", table_name="submissions")
    op.drop_index("ix_submissions_user_time", table_name="submissions")
    op.drop_index("ix_submissions_user_id", table_name="submissions")
    op.drop_table("submissions")

    op.drop_table("language_profiles")
