"""比赛 DTO（API_CONTRACT §7，P5）。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    PlainSerializer,
    WithJsonSchema,
    field_validator,
)

from app.schemas.common import BigId, UTCDateTime
from app.schemas.problem import ProblemDetail
from app.schemas.submission import SubmissionSummary

ContestStatus = Literal["draft", "published", "cancelled"]
ContestPhase = Literal["upcoming", "running", "ended"]
RegistrationStatus = Literal["active", "cancelled"]
StandingProblemStatus = Literal["solved", "failed", "pending", "untouched"]

MAX_BINDING_ID = 9223372036854775807


def _parse_binding_id(value: object) -> int:
    """十进制字符串（兼容 JSON 整数）-> int，范围 1..bigint 上限。"""
    if isinstance(value, bool):
        raise ValueError("必须为十进制整数")
    if isinstance(value, int):
        number = value
    elif isinstance(value, str):
        if (
            not value
            or not value.isascii()
            or not value.isdigit()
            or (len(value) > 1 and value[0] == "0")
        ):
            raise ValueError("必须为十进制整数")
        number = int(value)
    else:
        raise ValueError("必须为十进制整数")
    if not 1 <= number <= MAX_BINDING_ID:
        raise ValueError(f"必须在 1..{MAX_BINDING_ID} 之间")
    return number


#: 比赛题目绑定输入 ID：按十进制字符串发送，兼容旧客户端 JSON 整数（API_CONTRACT §7.4）
BindingId = Annotated[
    int,
    BeforeValidator(_parse_binding_id),
    PlainSerializer(lambda v: str(v), return_type=str, when_used="json"),
    WithJsonSchema(
        {
            "type": "string",
            "pattern": "^[1-9][0-9]*$",
            "description": "十进制字符串 ID，兼容 JSON 整数；范围 1..9223372036854775807",
        },
        mode="validation",
    ),
]


class RegistrationInfo(BaseModel):
    registered: bool
    status: RegistrationStatus


class ContestListItem(BaseModel):
    id: BigId
    title: str
    description_md: str
    status: ContestStatus
    phase: ContestPhase
    server_time: UTCDateTime
    start_at: UTCDateTime
    end_at: UTCDateTime
    registration_open_at: UTCDateTime
    registration_close_at: UTCDateTime
    penalty_seconds: int
    allowed_languages: list[str]
    problem_count: int
    registration: RegistrationInfo | None
    created_by: BigId


class ContestDetail(ContestListItem):
    pass


class ContestProblemItem(BaseModel):
    label: str
    title: str
    ordinal: int


class ContestProblemListResponse(BaseModel):
    items: list[ContestProblemItem]


class ContestProblemDetail(ProblemDetail):
    contest_id: BigId
    label: str


class ContestSubmissionCreate(BaseModel):
    problem_label: str = Field(min_length=1, max_length=8)
    language_key: str = Field(min_length=1, max_length=32)
    source_code: str


class ContestStandingProblem(BaseModel):
    label: str
    status: StandingProblemStatus
    attempts: int
    penalty_seconds: int
    first_ac_at: UTCDateTime | None


class ContestStandingUser(BaseModel):
    id: BigId
    username: str
    nickname: str


class ContestStandingsEntry(BaseModel):
    rank: int
    user: ContestStandingUser
    solved: int
    penalty_seconds: int
    last_ac_at: UTCDateTime | None
    pending_count: int
    wrong_count: int
    ce_count: int
    se_count: int
    problems: list[ContestStandingProblem]
    status: Literal["active", "disabled"]


class ContestStandingsResponse(BaseModel):
    items: list[ContestStandingsEntry]
    page: int
    page_size: int
    total: int
    generated_at: UTCDateTime
    rule_version: Literal["acm-v1"] = "acm-v1"
    provisional: bool
    pending_count: int
    unresolved_system_errors: int


class ContestProblemWrite(BaseModel):
    problem_id: BindingId
    version_id: BindingId
    label: str = Field(min_length=1, max_length=8)


class ContestCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description_md: str = ""
    start_at: datetime
    end_at: datetime
    registration_open_at: datetime
    registration_close_at: datetime | None = None
    penalty_seconds: int = Field(default=1200, ge=0, le=7200)
    allowed_languages: list[str] = Field(default_factory=lambda: ["cpp17", "python3"])
    problems: list[ContestProblemWrite] = Field(min_length=1, max_length=30)

    @field_validator("start_at", "end_at", "registration_open_at", "registration_close_at")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("时间必须包含时区")
        return value


class ContestUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    description_md: str | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    registration_open_at: datetime | None = None
    registration_close_at: datetime | None = None
    penalty_seconds: int | None = Field(default=None, ge=0, le=7200)
    allowed_languages: list[str] | None = None
    problems: list[ContestProblemWrite] | None = Field(default=None, min_length=1, max_length=30)

    @field_validator("start_at", "end_at", "registration_open_at", "registration_close_at")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("时间必须包含时区")
        return value


class AdminContestProblem(BaseModel):
    label: str
    ordinal: int
    problem_id: BigId
    version_id: BigId
    problem_slug: str
    problem_title: str
    version_no: int


class AdminContestSummary(BaseModel):
    id: BigId
    title: str
    description_md: str
    status: ContestStatus
    phase: ContestPhase
    start_at: UTCDateTime
    end_at: UTCDateTime
    registration_open_at: UTCDateTime
    registration_close_at: UTCDateTime
    penalty_seconds: int
    allowed_languages: list[str]
    problem_count: int
    created_by: BigId
    created_at: UTCDateTime
    published_at: UTCDateTime | None = None


class AdminContestDetail(AdminContestSummary):
    problems: list[AdminContestProblem]


class SystemErrorAckRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=200)


class SystemErrorAckResponse(BaseModel):
    run_id: BigId
    acknowledged_by: BigId | None
    acknowledged_at: UTCDateTime
    reason: str


__all__ = [
    "AdminContestDetail",
    "AdminContestProblem",
    "AdminContestSummary",
    "ContestCreateRequest",
    "ContestDetail",
    "ContestListItem",
    "ContestProblemDetail",
    "ContestProblemItem",
    "ContestProblemListResponse",
    "ContestProblemWrite",
    "ContestStandingProblem",
    "ContestStandingsEntry",
    "ContestStandingsResponse",
    "ContestSubmissionCreate",
    "ContestUpdateRequest",
    "RegistrationInfo",
    "SystemErrorAckRequest",
    "SystemErrorAckResponse",
    "SubmissionSummary",
]
