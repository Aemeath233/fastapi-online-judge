"""Limits and wire types for statement attachments."""

import re
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

ATTACHMENT_COUNT = 10
ATTACHMENT_FILE_BYTES = 5 * 1024 * 1024
ATTACHMENT_TOTAL_BYTES = 15 * 1024 * 1024
ATTACHMENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,74}\.[A-Za-z0-9]{1,4}")
AttachmentName = Annotated[str, StringConstraints(min_length=3, max_length=80)]


class AttachmentInfo(BaseModel):
    filename: str
    size: int
    is_image: bool


class AttachmentUpload(BaseModel):
    filename: AttachmentName
    content_base64: str = Field(max_length=4 * ((ATTACHMENT_FILE_BYTES + 2) // 3))


class AttachmentChanges(BaseModel):
    remove: list[AttachmentName] = Field(default_factory=list, max_length=ATTACHMENT_COUNT)
    add: list[AttachmentUpload] = Field(default_factory=list, max_length=ATTACHMENT_COUNT)
