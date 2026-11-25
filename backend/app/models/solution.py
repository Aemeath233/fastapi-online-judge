"""One editable solution per author and practice problem."""

from sqlalchemy import BigInteger, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class ProblemSolution(TimestampMixin, Base):
    __tablename__ = "problem_solutions"
    __table_args__ = (
        UniqueConstraint("problem_id", "author_id", name="uq_problem_solution_author"),
        Index("ix_problem_solutions_problem_id", "problem_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    problem_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("problems.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    body_md: Mapped[str] = mapped_column(Text, nullable=False)
