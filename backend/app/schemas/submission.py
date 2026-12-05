"""提交、评测结果与语言 DTO（API_CONTRACT §4.1/§5/§10.3）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import BigId, PositiveBigId, UTCDateTime

RunState = Literal["QUEUED", "COMPILING", "RUNNING", "FINISHED"]
Verdict = Literal["AC", "WA", "CE", "TLE", "MLE", "OLE", "RE", "SE", "SKIPPED"]


class SubmissionCreate(BaseModel):
    problem_id: str
    problem_version_id: PositiveBigId | None = None
    language_key: str = Field(min_length=1, max_length=32)
    source_code: str


class SubmissionAccepted(BaseModel):
    submission_id: BigId
    context: Literal["practice", "contest"]
    problem_id: BigId
    language_key: str
    state: RunState
    verdict: Verdict | None
    current_run_id: BigId
    generation: int
    submitted_at: UTCDateTime
    location: str


class SubmissionUser(BaseModel):
    id: BigId
    username: str
    nickname: str


class SubmissionProblem(BaseModel):
    id: BigId
    slug: str
    title: str


class SubmissionSummary(BaseModel):
    id: BigId
    user: SubmissionUser
    problem: SubmissionProblem
    contest_id: BigId | None
    contest_label: str | None
    language_key: str
    state: RunState
    verdict: Verdict | None
    effective_verdict: Verdict | None
    cpu_ms: int | None
    memory_bytes: int | None
    is_official: bool
    submitted_at: UTCDateTime


class RunInfo(BaseModel):
    id: BigId
    generation: int
    state: RunState
    verdict: Verdict | None
    attempt_count: int
    queued_at: UTCDateTime
    started_at: UTCDateTime | None
    finished_at: UTCDateTime | None
    max_cpu_ms: int | None
    max_memory_bytes: int | None
    total_cpu_ms: int | None


class CaseResult(BaseModel):
    ordinal: int
    case_id: str
    verdict: Verdict | None
    cpu_ms: int | None
    wall_ms: int | None
    memory_bytes: int | None
    exit_code: int | None
    signal: int | None


class SubmissionDetail(SubmissionSummary):
    problem_version: dict[str, int | str]
    current_run: RunInfo
    effective_run: RunInfo | None
    rejudging: bool
    case_results: list[CaseResult]
    compile_log: str | None
    compile_log_truncated: bool
    internal_error_code: str | None


class SubmissionSource(BaseModel):
    submission_id: BigId
    language_key: str
    source_code: str


class Language(BaseModel):
    language_key: str
    display_name: str
    profile_version: str
    environment_version: str
    enabled: bool
    source_max_bytes: int
    defaults: dict[str, int]


class LanguageListResponse(BaseModel):
    items: list[Language]


class RejudgeAccepted(BaseModel):
    submission_id: BigId
    previous_generation: int
    generation: int
    run_id: BigId
    state: RunState
    effective_run_id: BigId | None
    queued_at: UTCDateTime
    location: str


class JudgeHealth(BaseModel):
    status: Literal["ok", "unavailable"]
    version: str | None
    latency_ms: int | None
    checked_at: UTCDateTime
    error: str | None = None
