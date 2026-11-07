"""判题相关模型：语言 profile、提交、运行、逐点结果与事务发件箱（API_CONTRACT §6/§12）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class LanguageProfile(Base):
    __tablename__ = "language_profiles"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    language_key: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    profile_version: Mapped[str] = mapped_column(String(32), nullable=False)
    environment_version: Mapped[str] = mapped_column(String(120), nullable=False)
    source_filename: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    compile_argv: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    run_argv: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    defaults: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    source_max_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=65536)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Submission(Base):
    __tablename__ = "submissions"
    __table_args__ = (
        UniqueConstraint("user_id", "scope", "idempotency_key", name="uq_submissions_idempotency"),
        Index("ix_submissions_user_time", "user_id", "submitted_at", "id"),
        Index("ix_submissions_problem_time", "problem_id", "submitted_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    problem_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("problems.id", ondelete="RESTRICT"), nullable=False
    )
    problem_version_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("problem_versions.id", ondelete="RESTRICT"), nullable=False
    )
    language_profile_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("language_profiles.id", ondelete="RESTRICT"), nullable=False
    )
    source_code: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[str] = mapped_column(String(16), nullable=False, default="practice")
    scope: Mapped[str] = mapped_column(String(32), nullable=False, default="submit.practice")
    contest_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    contest_problem_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    is_official: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("judge_runs.id", use_alter=True), nullable=True
    )
    effective_run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("judge_runs.id", use_alter=True), nullable=True
    )


class JudgeRun(Base):
    __tablename__ = "judge_runs"
    __table_args__ = (
        UniqueConstraint("submission_id", "generation", name="uq_judge_runs_generation"),
        Index("ix_judge_runs_state_lease", "state", "lease_expires_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    submission_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    generation: Mapped[int] = mapped_column(Integer, nullable=False)
    problem_version_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("problem_versions.id", ondelete="RESTRICT"), nullable=False
    )
    language_profile_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("language_profiles.id", ondelete="RESTRICT"), nullable=False
    )
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="QUEUED")
    verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempt_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    queued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    max_cpu_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_memory_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    total_cpu_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    compile_log: Mapped[str | None] = mapped_column(Text, nullable=True)
    compile_log_truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    internal_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    se_acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    se_acknowledged_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    se_acknowledgement_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)


class JudgeCaseResult(Base):
    __tablename__ = "judge_case_results"
    __table_args__ = (
        UniqueConstraint("run_id", "test_case_id", name="uq_judge_case_results_case"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("judge_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attempt_token: Mapped[str] = mapped_column(String(64), nullable=False)
    test_case_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("test_cases.id", ondelete="CASCADE"), nullable=False
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    cpu_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    wall_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memory_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    signal: Mapped[int | None] = mapped_column(Integer, nullable=True)


class OutboxEvent(Base):
    __tablename__ = "outbox_events"
    __table_args__ = (UniqueConstraint("run_id", "dispatch_seq", name="uq_outbox_run_seq"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("judge_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dispatch_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claim_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(String(200), nullable=True)


class IdempotencyRecord(Base):
    """非提交类幂等写（scope=rejudge）的原受理响应持久化。"""

    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint("user_id", "scope", "idempotency_key", name="uq_idempotency_records_key"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[str] = mapped_column(String(32), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
