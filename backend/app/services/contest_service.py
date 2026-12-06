"""比赛业务服务：管理、报名、题面权限与比赛提交（API_CONTRACT §7，P5）。"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import enforce_rate_limit
from app.judge.execution import supports_language
from app.models import (
    Contest,
    ContestProblem,
    ContestRegistration,
    IdempotencyRecord,
    JudgeRun,
    LanguageProfile,
    OutboxEvent,
    Problem,
    ProblemVersion,
    Submission,
    TestSuite,
    User,
)
from app.schemas.common import parse_positive_big_id
from app.schemas.contest import (
    AdminContestDetail,
    AdminContestProblem,
    AdminContestSummary,
    ContestCreateRequest,
    ContestDetail,
    ContestListItem,
    ContestProblemDetail,
    ContestProblemItem,
    ContestProblemListResponse,
    ContestProblemWrite,
    ContestUpdateRequest,
    RegistrationInfo,
)
from app.schemas.problem import (
    ContextInfo,
    Limits,
    Sample,
    Tag,
    VersionRef,
)
from app.schemas.submission import SubmissionAccepted
from app.services import audit, contest_standings, problem_service
from app.services.source_validation import encode_source, validate_source
from app.services.submission_service import (
    _field_error,
    _find_record,
    _lock_user,
    _pending_count,
    _record_conflict,
    accepted_payload,
    validate_idempotency_key,
)

settings = get_settings()

SCOPE_SUBMIT_CONTEST = "submit.contest"
LABEL_PATTERN = re.compile(r"^[A-Z0-9]{1,8}$")
PENALTY_VERDICTS = {"WA", "TLE", "MLE", "OLE", "RE"}


async def _now(db: AsyncSession) -> datetime:
    return (await db.execute(select(func.clock_timestamp()))).scalar_one()


def _field(field: str, message: str) -> AppError:
    return _field_error(field, message)


def _conflict(code: str, message: str, status: int = 409) -> AppError:
    return AppError(code, message, status)


def phase_of(contest: Contest, now: datetime):  # type: ignore[no-untyped-def]
    if now < contest.start_at:
        return "upcoming"
    if now < contest.end_at:
        return "running"
    return "ended"


def _languages(value: list[str]) -> list[str]:
    return [lang for lang in value if lang in problem_service.AVAILABLE_LANGUAGES]


async def _lock_contest(db: AsyncSession, contest_id: int) -> Contest:
    contest = (
        await db.execute(
            select(Contest)
            .where(Contest.id == contest_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if contest is None:
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    return contest


async def _get_contest(db: AsyncSession, contest_id: str) -> Contest:
    try:
        cid = parse_positive_big_id(contest_id)
    except ValueError:
        raise AppError("NOT_FOUND", "比赛不存在", 404) from None
    contest = await db.get(Contest, cid)
    if contest is None:
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    return contest


async def _registration(
    db: AsyncSession, contest_id: int, user_id: int
) -> ContestRegistration | None:
    return (
        await db.execute(
            select(ContestRegistration).where(
                ContestRegistration.contest_id == contest_id,
                ContestRegistration.user_id == user_id,
            )
        )
    ).scalar_one_or_none()


async def _registration_info(
    db: AsyncSession, contest: Contest, viewer: User | None
) -> RegistrationInfo | None:
    if viewer is None:
        return None
    reg = await _registration(db, contest.id, viewer.id)
    if reg is None:
        return RegistrationInfo(registered=False, status="cancelled")
    return RegistrationInfo(registered=reg.status == "active", status=reg.status)  # type: ignore[arg-type]


async def _problem_count(db: AsyncSession, contest_id: int) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(ContestProblem)
            .where(ContestProblem.contest_id == contest_id)
        )
    ).scalar_one()


def _base_fields(contest: Contest, *, now: datetime, problem_count: int) -> dict[str, Any]:
    return {
        "id": contest.id,
        "title": contest.title,
        "description_md": contest.description_md,
        "status": contest.status,
        "phase": phase_of(contest, now),
        "server_time": now,
        "start_at": contest.start_at,
        "end_at": contest.end_at,
        "registration_open_at": contest.registration_open_at,
        "registration_close_at": contest.registration_close_at,
        "penalty_seconds": contest.penalty_seconds,
        "allowed_languages": list(contest.allowed_languages or []),
        "problem_count": problem_count,
        "created_by": contest.created_by or 0,
    }


async def contest_item(
    db: AsyncSession, contest: Contest, viewer: User | None, now: datetime
) -> ContestListItem:
    return ContestListItem(
        **_base_fields(contest, now=now, problem_count=await _problem_count(db, contest.id)),
        registration=await _registration_info(db, contest, viewer),
    )


async def contest_detail(
    db: AsyncSession, contest: Contest, viewer: User | None, now: datetime
) -> ContestDetail:
    item = await contest_item(db, contest, viewer, now)
    return ContestDetail(**item.model_dump())


async def list_public_contests(
    db: AsyncSession,
    viewer: User | None,
    *,
    page: int,
    page_size: int,
    phase: str | None,
) -> tuple[list[ContestListItem], int]:
    now = await _now(db)
    stmt = select(Contest).where(Contest.status == "published")
    if phase == "upcoming":
        stmt = stmt.where(Contest.start_at > now)
    elif phase == "running":
        stmt = stmt.where(Contest.start_at <= now, Contest.end_at > now)
    elif phase == "ended":
        stmt = stmt.where(Contest.end_at <= now)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        (
            await db.execute(
                stmt.order_by(Contest.start_at.desc(), Contest.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return [await contest_item(db, c, viewer, now) for c in rows], total


async def public_contest(db: AsyncSession, contest_id: str, viewer: User | None) -> ContestDetail:
    contest = await _get_contest(db, contest_id)
    if contest.status == "draft":
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    return await contest_detail(db, contest, viewer, await _now(db))


def _validate_times(contest: Contest) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []

    def add(field: str, message: str) -> None:
        errors.append({"field": field, "message": message})

    if contest.start_at >= contest.end_at:
        add("end_at", "结束时间必须晚于开始时间")
    if contest.registration_open_at > contest.registration_close_at:
        add("registration_close_at", "报名截止时间不能早于报名开始时间")
    if contest.registration_close_at > contest.end_at:
        add("registration_close_at", "报名截止时间不能晚于比赛结束时间")
    return errors


def _raise_fields(errors: list[dict[str, str]]) -> None:
    raise AppError("VALIDATION_ERROR", "字段校验失败", 422, {"fields": errors})


async def _validate_languages(db: AsyncSession, languages: list[str]) -> None:
    if not languages:
        raise _field("allowed_languages", "至少选择一种语言")
    if any(
        lang not in problem_service.AVAILABLE_LANGUAGES or not supports_language(lang)
        for lang in languages
    ):
        raise _field("allowed_languages", "包含不可用语言")
    enabled = set(
        (
            await db.execute(
                select(LanguageProfile.language_key).where(
                    LanguageProfile.language_key.in_(languages),
                    LanguageProfile.enabled.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    if enabled != set(languages):
        raise _field("allowed_languages", "包含当前未启用的语言")


async def _validate_problem_bindings(
    db: AsyncSession, writes: list[ContestProblemWrite], contest_languages: list[str]
) -> list[tuple[Problem, ProblemVersion]]:
    labels = [w.label for w in writes]
    if len(set(labels)) != len(labels):
        raise _field("problems", "题目标号重复")
    if any(not LABEL_PATTERN.match(label) for label in labels):
        raise _field("problems", "题目标号必须为 1–8 位大写字母或数字")
    result: list[tuple[Problem, ProblemVersion]] = []
    for write in writes:
        problem = await db.get(Problem, int(write.problem_id))
        if problem is None or problem.status == "archived":
            raise _field("problems", f"题目 {write.problem_id} 不存在或已归档")
        version = await db.get(ProblemVersion, int(write.version_id))
        if version is None or version.problem_id != problem.id:
            raise _field("problems", f"版本 {write.version_id} 不属于题目 {write.problem_id}")
        if version.status != "published":
            raise _field("problems", f"版本 {write.version_id} 尚未发布")
        suite = await db.get(TestSuite, version.test_suite_id) if version.test_suite_id else None
        if suite is None or suite.case_count < 1:
            raise _field("problems", f"版本 {write.version_id} 缺少完整测试集")
        common = set(version.allowed_languages or []) & set(contest_languages)
        if not common:
            raise _field("problems", f"版本 {write.version_id} 与比赛语言白名单无交集")
        result.append((problem, version))
    return result


async def _replace_problems(
    db: AsyncSession, contest: Contest, writes: list[ContestProblemWrite]
) -> None:
    bindings = await _validate_problem_bindings(db, writes, list(contest.allowed_languages))
    existing = (
        (await db.execute(select(ContestProblem).where(ContestProblem.contest_id == contest.id)))
        .scalars()
        .all()
    )
    for row in existing:
        await db.delete(row)
    await db.flush()
    for ordinal, (write, (problem, version)) in enumerate(
        zip(writes, bindings, strict=True), start=1
    ):
        db.add(
            ContestProblem(
                contest_id=contest.id,
                problem_id=problem.id,
                problem_version_id=version.id,
                label=write.label,
                ordinal=ordinal,
            )
        )
    await db.flush()


async def create_contest(
    db: AsyncSession,
    *,
    body: ContestCreateRequest,
    actor_id: int,
    request_id: str | None,
) -> Contest:
    close = body.registration_close_at or body.end_at
    contest = Contest(
        title=body.title,
        description_md=body.description_md,
        status="draft",
        start_at=body.start_at,
        end_at=body.end_at,
        registration_open_at=body.registration_open_at,
        registration_close_at=close,
        penalty_seconds=body.penalty_seconds,
        allowed_languages=body.allowed_languages,
        created_by=actor_id,
    )
    errors = _validate_times(contest)
    if errors:
        _raise_fields(errors)
    await _validate_languages(db, body.allowed_languages)
    db.add(contest)
    await db.flush()
    await _replace_problems(db, contest, body.problems)
    await audit.record(
        db,
        actor_id=actor_id,
        action="contest.create",
        object_type="contest",
        object_id=contest.id,
        summary=f"创建比赛 {contest.title}（{len(body.problems)} 题）",
        request_id=request_id,
    )
    await db.flush()
    return contest


async def update_contest(
    db: AsyncSession,
    *,
    contest: Contest,
    body: ContestUpdateRequest,
    actor_id: int,
    request_id: str | None,
) -> Contest:
    contest = await _lock_contest(db, contest.id)
    now = await _now(db)
    if contest.status == "cancelled":
        raise _conflict("CONTEST_CANCELLED", "比赛已取消")
    if now >= contest.start_at:
        raise _conflict("CONTEST_STARTED", "比赛已开始，配置不可修改")
    fields = body.model_fields_set
    if "title" in fields and body.title is not None:
        contest.title = body.title
    if "description_md" in fields and body.description_md is not None:
        contest.description_md = body.description_md
    if "start_at" in fields and body.start_at is not None:
        contest.start_at = body.start_at
    if "end_at" in fields and body.end_at is not None:
        contest.end_at = body.end_at
    if "registration_open_at" in fields and body.registration_open_at is not None:
        contest.registration_open_at = body.registration_open_at
    if "registration_close_at" in fields and body.registration_close_at is not None:
        contest.registration_close_at = body.registration_close_at
    if "penalty_seconds" in fields and body.penalty_seconds is not None:
        contest.penalty_seconds = body.penalty_seconds
    if "allowed_languages" in fields and body.allowed_languages is not None:
        contest.allowed_languages = body.allowed_languages
        await _validate_languages(db, body.allowed_languages)
    errors = _validate_times(contest)
    if errors:
        _raise_fields(errors)
    if body.problems is not None:
        await _replace_problems(db, contest, body.problems)
    await audit.record(
        db,
        actor_id=actor_id,
        action="contest.update",
        object_type="contest",
        object_id=contest.id,
        summary=f"更新比赛 {contest.title} 字段：{sorted(fields)}",
        request_id=request_id,
    )
    await db.flush()
    return contest


async def publish_contest(
    db: AsyncSession, *, contest: Contest, actor_id: int, request_id: str | None
) -> Contest:
    contest = await _lock_contest(db, contest.id)
    if contest.status == "cancelled":
        raise _conflict("CONTEST_CANCELLED", "比赛已取消")
    if contest.status == "published":
        return contest
    errors = _validate_times(contest)
    if errors:
        _raise_fields(errors)
    await _validate_languages(db, list(contest.allowed_languages or []))
    problems = (
        (
            await db.execute(
                select(ContestProblem)
                .where(ContestProblem.contest_id == contest.id)
                .order_by(ContestProblem.ordinal)
            )
        )
        .scalars()
        .all()
    )
    if not problems:
        raise _field("problems", "至少绑定一道题目")
    for item in problems:
        version = await db.get(ProblemVersion, item.problem_version_id)
        problem = await db.get(Problem, item.problem_id)
        if version is None or problem is None or version.status != "published":
            raise _field("problems", f"题目标号 {item.label} 的版本不可用")
        if problem.status == "archived":
            # 草稿保存后题目可能被归档，发布时按 API_CONTRACT §7.4 拒绝并保留草稿
            raise _field("problems", f"题目标号 {item.label} 的题目已归档")
        suite = await db.get(TestSuite, version.test_suite_id) if version.test_suite_id else None
        if suite is None or suite.case_count < 1:
            raise _field("problems", f"题目标号 {item.label} 缺少完整测试集")
        if not set(version.allowed_languages or []) & set(contest.allowed_languages or []):
            raise _field("problems", f"题目标号 {item.label} 与比赛语言白名单无交集")
    now = await _now(db)
    if now >= contest.end_at:
        raise _conflict("CONTEST_ENDED", "比赛已结束，无法发布")
    contest.status = "published"
    contest.published_at = now
    await audit.record(
        db,
        actor_id=actor_id,
        action="contest.publish",
        object_type="contest",
        object_id=contest.id,
        summary=f"发布比赛 {contest.title}（{len(problems)} 题）",
        request_id=request_id,
    )
    await db.flush()
    return contest


async def cancel_contest(
    db: AsyncSession, *, contest: Contest, actor_id: int, request_id: str | None
) -> Contest:
    contest = await _lock_contest(db, contest.id)
    if contest.status == "cancelled":
        return contest
    contest.status = "cancelled"
    await audit.record(
        db,
        actor_id=actor_id,
        action="contest.cancel",
        object_type="contest",
        object_id=contest.id,
        summary=f"取消比赛 {contest.title}",
        request_id=request_id,
    )
    await db.flush()
    return contest


async def admin_contest_detail(
    db: AsyncSession, contest: Contest, now: datetime
) -> AdminContestDetail:
    problems = (
        await db.execute(
            select(ContestProblem, Problem, ProblemVersion)
            .join(Problem, Problem.id == ContestProblem.problem_id)
            .join(ProblemVersion, ProblemVersion.id == ContestProblem.problem_version_id)
            .where(ContestProblem.contest_id == contest.id)
            .order_by(ContestProblem.ordinal)
        )
    ).all()
    base = AdminContestSummary(
        **_base_fields(contest, now=now, problem_count=len(problems)),
        created_at=contest.created_at,
        published_at=contest.published_at,
    )
    return AdminContestDetail(
        **base.model_dump(),
        problems=[
            AdminContestProblem(
                label=item.label,
                ordinal=item.ordinal,
                problem_id=problem.id,
                version_id=version.id,
                problem_slug=problem.slug,
                problem_title=problem.title,
                version_no=version.version_no,
            )
            for item, problem, version in problems
        ],
    )


async def admin_contest_summary(
    db: AsyncSession, contest: Contest, now: datetime
) -> AdminContestSummary:
    return AdminContestSummary(
        **_base_fields(contest, now=now, problem_count=await _problem_count(db, contest.id)),
        created_at=contest.created_at,
        published_at=contest.published_at,
    )


async def register_contest(db: AsyncSession, *, contest: Contest, user: User) -> Contest:
    contest = await _lock_contest(db, contest.id)
    if contest.status == "draft":
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    if contest.status == "cancelled":
        raise _conflict("CONTEST_CANCELLED", "比赛已取消")
    if user.role != "user" or user.status != "active":
        raise AppError("FORBIDDEN", "当前账号不能报名", 403)
    now = await _now(db)
    if not (contest.registration_open_at <= now < contest.registration_close_at):
        raise _conflict("REGISTRATION_CLOSED", "报名窗口已关闭")
    reg = await _registration(db, contest.id, user.id)
    now_ts = now
    if reg is not None and reg.status == "active":
        raise _conflict("REGISTRATION_ALREADY_EXISTS", "已报名该比赛")
    if reg is None:
        reg = ContestRegistration(
            contest_id=contest.id,
            user_id=user.id,
            status="active",
            registered_at=now_ts,
        )
        db.add(reg)
    else:
        reg.status = "active"
        reg.cancelled_at = None
        reg.registered_at = now_ts
    await db.flush()
    return contest


async def unregister_contest(db: AsyncSession, *, contest: Contest, user: User) -> None:
    contest = await _lock_contest(db, contest.id)
    if contest.status == "cancelled":
        raise _conflict("CONTEST_CANCELLED", "比赛已取消")
    now = await _now(db)
    if not (contest.registration_open_at <= now < contest.start_at):
        raise _conflict("REGISTRATION_CLOSED", "当前不可取消报名")
    reg = await _registration(db, contest.id, user.id)
    if reg is None or reg.status != "active":
        raise AppError("NOT_FOUND", "未报名该比赛", 404)
    reg.status = "cancelled"
    reg.cancelled_at = now
    await db.flush()


def _require_started(contest: Contest, now: datetime, viewer: User | None) -> None:
    if contest.status == "draft":
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    if viewer is not None and viewer.role == "admin":
        return
    if now < contest.start_at:
        raise AppError("CONTEST_NOT_STARTED", "比赛尚未开始", 403)
    if viewer is None:
        raise AppError("AUTH_REQUIRED", "请先登录", 401)


async def _require_problem_access(
    db: AsyncSession, contest: Contest, viewer: User | None, now: datetime
) -> None:
    if contest.status == "draft":
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    if viewer is not None and viewer.role == "admin":
        return
    if now < contest.start_at:
        raise AppError("CONTEST_NOT_STARTED", "比赛尚未开始", 403)
    if viewer is None:
        raise AppError("AUTH_REQUIRED", "请先登录", 401)
    if now < contest.end_at:
        reg = await _registration(db, contest.id, viewer.id)
        if reg is None or reg.status != "active":
            raise AppError("CONTEST_NOT_REGISTERED", "未报名该比赛", 403)


async def contest_problems(
    db: AsyncSession, *, contest: Contest, viewer: User | None
) -> ContestProblemListResponse:
    now = await _now(db)
    await _require_problem_access(db, contest, viewer, now)
    rows = (
        await db.execute(
            select(ContestProblem, Problem.title)
            .join(Problem, Problem.id == ContestProblem.problem_id)
            .where(ContestProblem.contest_id == contest.id)
            .order_by(ContestProblem.ordinal)
        )
    ).all()
    return ContestProblemListResponse(
        items=[
            ContestProblemItem(label=item.label, title=title, ordinal=item.ordinal)
            for item, title in rows
        ]
    )


async def contest_attachment_version(
    db: AsyncSession, *, contest: Contest, label: str, viewer: User | None
) -> int | None:
    await _require_problem_access(db, contest, viewer, await _now(db))
    return await db.scalar(
        select(ContestProblem.problem_version_id).where(
            ContestProblem.contest_id == contest.id,
            ContestProblem.label == label,
        )
    )


async def contest_problem_detail(
    db: AsyncSession, *, contest: Contest, label: str, viewer: User | None
) -> ContestProblemDetail:
    now = await _now(db)
    await _require_problem_access(db, contest, viewer, now)
    row = (
        await db.execute(
            select(ContestProblem, Problem, ProblemVersion)
            .join(Problem, Problem.id == ContestProblem.problem_id)
            .join(ProblemVersion, ProblemVersion.id == ContestProblem.problem_version_id)
            .where(ContestProblem.contest_id == contest.id, ContestProblem.label == label)
        )
    ).one_or_none()
    if row is None:
        raise AppError("NOT_FOUND", "比赛题目不存在", 404)
    item, problem, version = row
    tag_map = await problem_service.tags_for_problems(db, [problem.id])
    return ContestProblemDetail(
        id=problem.id,
        slug=problem.slug,
        title=problem.title,
        difficulty=problem.difficulty,  # type: ignore[arg-type]
        tags=[Tag(id=t.id, name=t.name) for t in tag_map.get(problem.id, [])],
        statement_md=version.statement_md,
        input_spec_md=version.input_spec_md,
        output_spec_md=version.output_spec_md,
        hint_md=version.hint_md,
        samples=[Sample.model_validate(s) for s in version.samples],
        limits=Limits.model_validate(version.limits),
        checker=version.checker,  # type: ignore[arg-type]
        allowed_languages=[key for key in version.allowed_languages if supports_language(key)],
        version=VersionRef(
            id=version.id,
            version_no=version.version_no,
            published_at=version.published_at or version.created_at,
        ),
        visibility=problem.visibility,  # type: ignore[arg-type]
        status=problem.status,  # type: ignore[arg-type]
        context=ContextInfo(contest_id=contest.id, label=item.label),
        contest_id=contest.id,
        label=item.label,
    )


async def _authorize_replay_target(db: AsyncSession, user: User, contest_id: int) -> Contest:
    """按当前目标比赛判定访问资格；冲突无需读取旧记录即可返回（§7.3）。

    回滚分支使用稳定标量 ID 显式重读，避免依赖已过期的 ORM 属性。
    """
    if user.status != "active" or user.role not in ("user", "admin"):
        raise AppError("FORBIDDEN", "当前账号无权访问该提交", 403)
    contest = (
        await db.execute(
            select(Contest)
            .where(Contest.id == contest_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if contest is None or contest.status == "draft":
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    if contest.status == "cancelled":
        raise _conflict("CONTEST_CANCELLED", "比赛已取消")
    if user.role == "admin":
        return contest
    now = await _now(db)
    if now < contest.start_at:
        raise AppError("CONTEST_NOT_STARTED", "比赛尚未开始", 403)
    if now < contest.end_at:
        reg = await _registration(db, contest.id, user.id)
        if reg is None or reg.status != "active":
            raise AppError("CONTEST_NOT_REGISTERED", "未报名该比赛", 403)
    return contest


async def _authorize_replay_record(
    db: AsyncSession, user: User, contest: Contest, record: Any
) -> None:
    """同哈希命中后才校验历史提交归属与比赛关联，避免泄露旧受理信息。"""
    submission_id = record.response.get("submission_id")
    try:
        sid = parse_positive_big_id(submission_id)
    except (TypeError, ValueError):
        raise AppError("NOT_FOUND", "提交不存在", 404) from None
    submission = await db.get(Submission, sid)
    if (
        submission is None
        or submission.user_id != user.id
        or submission.contest_id != contest.id
        or submission.context != "contest"
    ):
        raise AppError("NOT_FOUND", "提交不存在", 404)


async def _handle_replay(
    db: AsyncSession, user: User, contest_id: int, record: Any, request_hash: str
) -> SubmissionAccepted:
    """三个幂等命中入口共用：目标授权 → 哈希冲突 → 原记录可读性。"""
    contest = await _authorize_replay_target(db, user, contest_id)
    _record_conflict(record, request_hash)
    await _authorize_replay_record(db, user, contest, record)
    return SubmissionAccepted.model_validate(record.response)


async def _replay_after_commit_conflict(
    db: AsyncSession,
    exc: IntegrityError,
    *,
    user_id: int,
    contest_id: int,
    idempotency_key: str,
    request_hash: str,
) -> SubmissionAccepted:
    """commit 冲突回滚后的统一处理：命中记录则重放，否则保留原异常。

    回滚已使原 ORM 对象过期，这里只用标量 ID 查询，并显式异步重读账号。
    """
    existing = await _find_record(db, user_id, SCOPE_SUBMIT_CONTEST, idempotency_key)
    if existing is None:
        raise exc
    current_user = (
        await db.execute(
            select(User).where(User.id == user_id).execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if current_user is None:
        raise AppError("AUTH_REQUIRED", "当前账号不可用，请重新登录", 401) from None
    return await _handle_replay(db, current_user, contest_id, existing, request_hash)


def contest_request_hash(contest_id: int, label: str, language_key: str, source_code: str) -> str:
    digest = hashlib.sha256(encode_source(source_code)).hexdigest()
    canonical = "|".join(
        [
            SCOPE_SUBMIT_CONTEST,
            f"/contests/{contest_id}/submissions",
            f"contest_id={contest_id}",
            f"problem_label={label}",
            f"language_key={language_key}",
            f"source_sha256={digest}",
        ]
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def accept_contest_submission(
    db: AsyncSession,
    user: User,
    *,
    contest: Contest,
    problem_label: str,
    language_key: str,
    source_code: str,
    idempotency_key: str,
) -> SubmissionAccepted:
    # 事务失败前保存稳定标量 ID；回滚会使 ORM 对象过期，后续不得再依赖其属性。
    user_id = user.id
    contest_id = contest.id
    request_hash = contest_request_hash(contest_id, problem_label, language_key, source_code)
    replay = await _find_record(db, user_id, SCOPE_SUBMIT_CONTEST, idempotency_key)
    if replay is not None:
        return await _handle_replay(db, user, contest_id, replay, request_hash)

    await _lock_user(db, user_id, SCOPE_SUBMIT_CONTEST)
    # 取得并发保护后复查：所有命中原记录的路径共用同一授权与冲突顺序。
    replay = await _find_record(db, user_id, SCOPE_SUBMIT_CONTEST, idempotency_key)
    if replay is not None:
        return await _handle_replay(db, user, contest_id, replay, request_hash)

    contest = await _lock_contest(db, contest.id)
    if contest.status == "draft":
        raise AppError("NOT_FOUND", "比赛不存在", 404)
    if contest.status == "cancelled":
        raise _conflict("CONTEST_CANCELLED", "比赛已取消")
    if user.role != "user" and user.role != "admin":
        raise AppError("FORBIDDEN", "当前账号不能提交", 403)
    # 状态已锁：使用数据库时钟判定窗口
    now = await _now(db)
    if not (contest.start_at <= now < contest.end_at):
        raise _conflict("CONTEST_ENDED", "比赛已结束，提交未受理")

    if user.role == "user":
        reg = await _registration(db, contest.id, user_id)
        if reg is None or reg.status != "active":
            raise AppError("CONTEST_NOT_REGISTERED", "未报名该比赛", 403)
        is_official = True
    else:
        is_official = False

    row = (
        await db.execute(
            select(ContestProblem, Problem, ProblemVersion)
            .join(Problem, Problem.id == ContestProblem.problem_id)
            .join(ProblemVersion, ProblemVersion.id == ContestProblem.problem_version_id)
            .where(
                ContestProblem.contest_id == contest.id,
                ContestProblem.label == problem_label,
            )
        )
    ).one_or_none()
    if row is None:
        raise AppError("NOT_FOUND", "比赛题目不存在", 404)
    item, problem, version = row
    if (
        not supports_language(language_key)
        or language_key not in (contest.allowed_languages or [])
        or language_key not in (version.allowed_languages or [])
    ):
        raise AppError("LANGUAGE_NOT_ALLOWED", "该语言不在比赛或题目允许范围内", 422)
    profile = (
        await db.execute(
            select(LanguageProfile).where(
                LanguageProfile.language_key == language_key,
                LanguageProfile.enabled.is_(True),
            )
        )
    ).scalar_one_or_none()
    if profile is None:
        raise AppError("LANGUAGE_NOT_ALLOWED", "该语言当前不可用", 422)
    validate_source(source_code, profile.source_max_bytes)

    await enforce_rate_limit(f"submit:u:{user_id}:minute", settings.submit_rate_per_minute, 60)
    if settings.submit_min_interval_ms > 0:
        await enforce_rate_limit(
            f"submit:u:{user_id}:interval",
            1,
            max(1, (settings.submit_min_interval_ms + 999) // 1000),
        )
    if await _pending_count(db, user_id) >= settings.submit_pending_limit:
        raise AppError("PENDING_LIMIT_REACHED", "待判提交数已达上限", 429)

    submission = Submission(
        user_id=user_id,
        problem_id=problem.id,
        problem_version_id=version.id,
        language_profile_id=profile.id,
        source_code=source_code,
        context="contest",
        scope=SCOPE_SUBMIT_CONTEST,
        contest_id=contest.id,
        contest_problem_id=item.id,
        is_official=is_official,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        submitted_at=now,
    )
    db.add(submission)
    await db.flush()
    run = JudgeRun(
        submission_id=submission.id,
        generation=1,
        problem_version_id=version.id,
        language_profile_id=profile.id,
        state="QUEUED",
        queued_at=now,
    )
    db.add(run)
    await db.flush()
    db.add(OutboxEvent(run_id=run.id, dispatch_seq=1, available_at=now))
    submission.current_run_id = run.id
    payload = accepted_payload(submission, run, language_key)
    payload["location"] = f"/contests/{contest.id}/submissions/{submission.id}"
    db.add(
        IdempotencyRecord(
            user_id=user_id,
            scope=SCOPE_SUBMIT_CONTEST,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            response=payload,
        )
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        return await _replay_after_commit_conflict(
            db,
            exc,
            user_id=user_id,
            contest_id=contest_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
    # 数据库事实已提交：推进受影响比赛的缓存代次，失败不影响 202 结果。
    await contest_standings.invalidate_contest_standings(contest_id)
    return SubmissionAccepted.model_validate(payload)


__all__ = [
    "accept_contest_submission",
    "admin_contest_detail",
    "admin_contest_summary",
    "cancel_contest",
    "contest_detail",
    "contest_item",
    "contest_problem_detail",
    "contest_problems",
    "create_contest",
    "phase_of",
    "public_contest",
    "publish_contest",
    "register_contest",
    "unregister_contest",
    "update_contest",
    "validate_idempotency_key",
]
