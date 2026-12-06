"""Immutable statement attachment contents and version references."""

from sqlalchemy import BigInteger, ForeignKey, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AttachmentBlob(Base):
    __tablename__ = "attachment_blobs"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    size: Mapped[int] = mapped_column(Integer)
    content: Mapped[bytes] = mapped_column(LargeBinary)


class VersionAttachment(Base):
    __tablename__ = "version_attachments"

    version_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("problem_versions.id", ondelete="CASCADE"), primary_key=True
    )
    filename: Mapped[str] = mapped_column(String(80), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64), ForeignKey("attachment_blobs.digest"))
    image_type: Mapped[str | None] = mapped_column(String(16))
