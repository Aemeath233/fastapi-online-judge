"""Problem solution read/write models."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.schemas.common import BigId, Page, UTCDateTime


class SolutionAuthor(BaseModel):
    id: BigId
    username: str
    nickname: str
    role: Literal["user", "admin"]


class SolutionItem(BaseModel):
    id: BigId
    title: str
    body_md: str
    author: SolutionAuthor
    created_at: UTCDateTime
    updated_at: UTCDateTime


class SolutionPage(Page[SolutionItem]):
    can_write: bool
    my_solution: SolutionItem | None


class SolutionWrite(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    body_md: str = Field(min_length=1, max_length=12000)

    @field_validator("title", "body_md")
    @classmethod
    def nonblank_text(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("内容不能为空白或包含空字符")
        return value
