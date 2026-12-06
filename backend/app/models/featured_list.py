"""Site-wide curated collections of practice problems."""

from sqlalchemy import BigInteger, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class FeaturedList(Base):
    __tablename__ = "featured_lists"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True)


class FeaturedListEntry(Base):
    __tablename__ = "featured_list_entries"
    __table_args__ = (Index("ix_featured_list_entries_problem", "problem_id"),)

    list_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("featured_lists.id", ondelete="CASCADE"), primary_key=True
    )
    problem_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("problems.id", ondelete="CASCADE"), primary_key=True
    )
