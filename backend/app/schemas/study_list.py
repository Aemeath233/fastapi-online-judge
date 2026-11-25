"""Study list request and response models."""

from typing import Annotated

from pydantic import BaseModel, StringConstraints, field_validator

from app.schemas.common import BigId, Page
from app.schemas.problem import PracticeStatus

PositiveId = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,18}$")]


class StudyListName(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]

    @field_validator("name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        if any(ord(char) < 32 for char in value):
            raise ValueError("题单名称不能包含控制字符")
        return value


class StudyListCreate(StudyListName):
    problem_id: PositiveId | None = None

    @field_validator("problem_id")
    @classmethod
    def valid_problem_id(cls, value: str | None) -> str | None:
        if value is not None and int(value) >= 2**63:
            raise ValueError("题目编号超出范围")
        return value


class StudyListRef(BaseModel):
    id: str
    name: str


class StudyListSummary(StudyListRef):
    total: int
    solved: int


class StudyListMembership(StudyListRef):
    added: bool


class StudyListsResponse(BaseModel):
    items: list[StudyListSummary]


class StudyMembershipResponse(BaseModel):
    items: list[StudyListMembership]


class StudyProblem(BaseModel):
    id: BigId
    slug: str
    title: str
    practice_status: PracticeStatus


class StudyListDetail(Page[StudyProblem]):
    list: StudyListSummary
    next_problem: StudyProblem | None
