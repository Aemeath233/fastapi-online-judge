"""模型集合（迁移与测试通过此入口导入全部模型）。"""

from app.models.attachment import AttachmentBlob, VersionAttachment
from app.models.base import Base, TimestampMixin
from app.models.contest import Contest, ContestProblem, ContestRegistration
from app.models.featured_list import FeaturedList, FeaturedListEntry
from app.models.judge import (
    IdempotencyRecord,
    JudgeCaseResult,
    JudgeRun,
    LanguageProfile,
    OutboxEvent,
    Submission,
)
from app.models.ops import RejudgeBatch, RejudgeBatchItem
from app.models.problem import (
    AuditLog,
    Problem,
    ProblemTag,
    ProblemVersion,
    Tag,
    TestCase,
    TestSuite,
)
from app.models.settings import SmtpSettings
from app.models.solution import ProblemSolution
from app.models.study_list import StudyList, StudyListEntry
from app.models.user import EmailChallenge, PasswordResetToken, User, UserSession

__all__ = [
    "Base",
    "TimestampMixin",
    "User",
    "UserSession",
    "PasswordResetToken",
    "EmailChallenge",
    "SmtpSettings",
    "ProblemSolution",
    "StudyList",
    "StudyListEntry",
    "FeaturedList",
    "FeaturedListEntry",
    "AttachmentBlob",
    "VersionAttachment",
    "Tag",
    "Problem",
    "ProblemTag",
    "ProblemVersion",
    "TestSuite",
    "TestCase",
    "AuditLog",
    "LanguageProfile",
    "Submission",
    "JudgeRun",
    "JudgeCaseResult",
    "OutboxEvent",
    "IdempotencyRecord",
    "Contest",
    "ContestProblem",
    "ContestRegistration",
    "RejudgeBatch",
    "RejudgeBatchItem",
]
