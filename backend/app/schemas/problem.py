"""题库/版本/数据包 DTO（API_CONTRACT §4、§10）。"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, Field, field_validator

from app.schemas.attachment import AttachmentChanges, AttachmentInfo
from app.schemas.common import BigId, PositiveBigId, UTCDateTime

Difficulty = Literal["easy", "medium", "hard"]
Visibility = Literal["private", "public"]
ProblemStatus = Literal["draft", "published", "archived"]
Checker = Literal["tokens", "exact"]
VersionStatus = Literal["draft", "published"]
LanguageKey = Literal["cpp17", "python3", "java21"]
PracticeStatus = Literal["solved", "attempted", "unattempted"]


def _unique_featured_ids(ids: list[int]) -> list[int]:
    if len(ids) != len(set(ids)):
        raise ValueError("精选题单编号不能重复")
    return ids


FeaturedListIds = Annotated[
    list[PositiveBigId], Field(max_length=30), AfterValidator(_unique_featured_ids)
]

#: V1 固定语言（display_name；`GET /languages` 按契约 §11 留待 P3 追加实值）
LANGUAGE_LABELS: dict[str, str] = {"cpp17": "C++17", "python3": "Python 3", "java21": "Java 21"}


class Tag(BaseModel):
    id: BigId
    name: str


class PublishProblemTarget(BaseModel):
    problem_id: PositiveBigId
    version_id: PositiveBigId


class PublishProblemBatchRequest(BaseModel):
    items: list[PublishProblemTarget] = Field(min_length=1, max_length=100)
    visibility: Literal["keep", "public", "private"]

    @field_validator("items")
    @classmethod
    def validate_unique_problems(
        cls, items: list[PublishProblemTarget]
    ) -> list[PublishProblemTarget]:
        if len({item.problem_id for item in items}) != len(items):
            raise ValueError("题目编号不能重复")
        return items


class PublishProblemError(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | list[Any] | None


class PublishProblemResult(BaseModel):
    problem_id: BigId
    version_id: BigId
    error: PublishProblemError | None


class PublishProblemBatchResponse(BaseModel):
    items: list[PublishProblemResult]


ProblemBatchAction = Literal["public", "private", "archive"]


class ProblemBatchUpdateRequest(BaseModel):
    problem_ids: list[PositiveBigId] = Field(min_length=1, max_length=100)
    action: ProblemBatchAction

    @field_validator("problem_ids")
    @classmethod
    def validate_unique_problems(cls, problem_ids: list[int]) -> list[int]:
        if len(set(problem_ids)) != len(problem_ids):
            raise ValueError("题目编号不能重复")
        return problem_ids


class ProblemBatchUpdateResult(BaseModel):
    problem_id: BigId
    error: PublishProblemError | None


class ProblemBatchUpdateResponse(BaseModel):
    items: list[ProblemBatchUpdateResult]


class Sample(BaseModel):
    ordinal: int
    input: str
    output: str
    explanation: str | None = None


class SampleInput(BaseModel):
    """写入侧样例：ordinal 由服务端按数组序 1..n 赋值。"""

    input: str
    output: str
    explanation: str | None = None


class Limits(BaseModel):
    cpu_ms: int = Field(default=1000, ge=1)
    wall_ms: int = Field(default=3000, ge=1)
    memory_bytes: int = Field(default=268435456, ge=1)
    output_bytes: int = Field(default=4194304, ge=1)


class VersionRef(BaseModel):
    id: BigId
    version_no: int
    published_at: UTCDateTime


class ContextInfo(BaseModel):
    contest_id: BigId | None = None
    label: str | None = None


class ProblemListItem(BaseModel):
    id: BigId
    slug: str
    title: str
    difficulty: Difficulty
    tags: list[Tag]
    accepted_count: int
    submission_count: int
    my_practice_status: PracticeStatus | None


class ProblemDetail(BaseModel):
    id: BigId
    slug: str
    title: str
    difficulty: Difficulty
    tags: list[Tag]
    statement_md: str
    input_spec_md: str
    output_spec_md: str
    hint_md: str | None
    samples: list[Sample]
    limits: Limits
    checker: Checker
    allowed_languages: list[str]
    version: VersionRef
    visibility: Visibility
    status: ProblemStatus
    context: ContextInfo


class ReportError(BaseModel):
    code: str
    message: str
    path: str | None = None


class ValidationReport(BaseModel):
    ok: bool
    case_count: int
    file_count: int
    total_bytes: int
    content_hash: str
    manifest: dict | None = None
    errors: list[ReportError]
    warnings: list[ReportError]


class AdminVersionSummary(BaseModel):
    id: BigId
    version_no: int
    status: VersionStatus
    published_at: UTCDateTime | None = None
    test_suite_id: BigId | None = None
    change_note: str | None = None
    is_current: bool


class AdminVersionDetail(BaseModel):
    id: BigId
    problem_id: BigId
    version_no: int
    status: VersionStatus
    statement_md: str
    input_spec_md: str
    output_spec_md: str
    hint_md: str | None
    samples: list[Sample]
    limits: Limits
    checker: Checker
    allowed_languages: list[str]
    test_suite_id: BigId | None = None
    change_note: str | None = None
    is_current: bool
    created_at: UTCDateTime
    published_at: UTCDateTime | None = None
    attachments: list[AttachmentInfo] = Field(default_factory=list)


class AdminProblemDetail(BaseModel):
    id: BigId
    slug: str
    title: str
    difficulty: Difficulty
    visibility: Visibility
    status: ProblemStatus
    tags: list[Tag]
    published_version: AdminVersionSummary | None = None
    draft_version: AdminVersionSummary | None = None
    versions_count: int
    versions: list[AdminVersionSummary] = Field(default_factory=list)
    created_at: UTCDateTime
    featured_list_ids: list[BigId] = Field(default_factory=list)


class CreateProblemRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    difficulty: Difficulty = "easy"
    visibility: Visibility = "private"
    tags: list[str] = Field(default_factory=list, max_length=8)


class ProblemPackageConfig(CreateProblemRequest):
    format_version: Literal[1]
    visibility: Visibility = "public"
    featured_list_ids: FeaturedListIds = Field(default_factory=list)
    input_spec_md: str = ""
    output_spec_md: str = ""
    hint_md: str | None = None
    samples: list[SampleInput] = Field(default_factory=list, max_length=20)
    limits: Limits = Field(default_factory=Limits)
    checker: Checker = "tokens"
    allowed_languages: list[LanguageKey] = Field(
        default=["cpp17", "python3"], min_length=1, max_length=3
    )

    @field_validator("title")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("内容不能为空白")
        return value

    @field_validator("allowed_languages")
    @classmethod
    def unique_languages(cls, value: list[LanguageKey]) -> list[LanguageKey]:
        if len(set(value)) != len(value):
            raise ValueError("语言不能重复")
        return value


class UpdateProblemRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    difficulty: Difficulty | None = None
    visibility: Visibility | None = None
    tags: list[str] | None = Field(default=None, max_length=8)


class CreateVersionRequest(BaseModel):
    change_note: str | None = Field(default=None, max_length=200)


class UpdateVersionRequest(BaseModel):
    statement_md: str | None = None
    input_spec_md: str | None = None
    output_spec_md: str | None = None
    hint_md: str | None = None
    samples: list[SampleInput] | None = None
    limits: Limits | None = None
    checker: Checker | None = None
    allowed_languages: list[str] | None = None
    test_suite_id: PositiveBigId | None = None
    change_note: str | None = Field(default=None, max_length=200)


class PublishProblemEditRequest(BaseModel):
    base_version_id: PositiveBigId
    base_version_status: VersionStatus
    problem: UpdateProblemRequest
    version: UpdateVersionRequest
    featured_list_ids: FeaturedListIds | None = None
    attachments: AttachmentChanges | None = None


class PublishProblemEditResponse(BaseModel):
    problem: AdminProblemDetail
    version: AdminVersionDetail


class TagListResponse(BaseModel):
    items: list[Tag]


class VersionListResponse(BaseModel):
    items: list[AdminVersionSummary]


class TestSuiteUploadResponse(BaseModel):
    test_suite_id: BigId
    report: ValidationReport


class ProblemImportResponse(BaseModel):
    problem: AdminProblemDetail
    report: ValidationReport
