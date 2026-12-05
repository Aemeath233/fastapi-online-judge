"""Request/result types for ephemeral practice runs."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import PositiveBigId

TrialMode = Literal["samples", "custom"]
TrialState = Literal["QUEUED", "RUNNING", "FINISHED", "COMPILE_ERROR", "FAILED"]


class TrialRunRequest(BaseModel):
    language_key: str = Field(min_length=1, max_length=32)
    source_code: str
    problem_version_id: PositiveBigId | None = None
    mode: TrialMode
    custom_input: str = Field(default="", max_length=16384)
    sample_ordinal: int | None = Field(default=None, ge=1, strict=True)


class TrialRunAccepted(BaseModel):
    id: UUID


class TrialCase(BaseModel):
    ordinal: int
    input: str
    expected: str | None
    stdout: str
    stderr: str
    status: Literal["MATCH", "MISMATCH", "OK", "RE", "TLE", "MLE", "OLE"]
    time_ms: int
    truncated: bool


class TrialRunResult(BaseModel):
    id: UUID
    mode: TrialMode
    state: TrialState = "QUEUED"
    cases: list[TrialCase] = Field(default_factory=list)
    compile_output: str | None = None
    message: str | None = None
