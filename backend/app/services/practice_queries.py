"""Shared SQL predicates for visible problems and a user's practice progress."""

from sqlalchemy import and_, select

from app.models import JudgeRun, Problem, Submission


def public_problem_filter():
    return and_(
        Problem.visibility == "public",
        Problem.status == "published",
        Problem.published_version_id.is_not(None),
    )


def practice_exists(user_id: int):
    return (
        select(Submission.id)
        .where(
            Submission.user_id == user_id,
            Submission.problem_id == Problem.id,
            Submission.context == "practice",
        )
        .exists()
    )


def practice_ac_exists(user_id: int):
    return (
        select(Submission.id)
        .join(JudgeRun, JudgeRun.id == Submission.effective_run_id)
        .where(
            Submission.user_id == user_id,
            Submission.problem_id == Problem.id,
            Submission.context == "practice",
            JudgeRun.verdict == "AC",
        )
        .exists()
    )
