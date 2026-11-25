"""Private practice collections and their membership."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class StudyList(Base):
    __tablename__ = "study_lists"
    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_study_list_owner_name"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    owner_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(40), nullable=False)


class StudyListEntry(Base):
    __tablename__ = "study_list_entries"
    __table_args__ = (Index("ix_study_list_entries_order", "list_id", "added_at", "problem_id"),)

    list_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("study_lists.id", ondelete="CASCADE"), primary_key=True
    )
    problem_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("problems.id", ondelete="CASCADE"), primary_key=True
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
