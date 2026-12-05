"""提交受理、读取序列化与管理员重判（API_CONTRACT §5/§6/§10.3/§12）。"""

from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import enforce_rate_limit
from app.judge.execution import supports_language
from app.models import (
    ContestProblem,
    IdempotencyRecord,
    JudgeCaseResult,
    JudgeRun,
    LanguageProfile,
    OutboxEvent,
    Problem,
    ProblemVersion,
    Submission,
    TestCase,
    User,
)
from app.schemas.common import parse_positive_big_id
from app.schemas.contest import SystemErrorAckResponse
from app.schemas.submission import (
    CaseResult,
    RejudgeAccepted,
    RunInfo,
    SubmissionAccepted,
    SubmissionDetail,
    SubmissionProblem,
    SubmissionSummary,
    SubmissionUser,
)
from app.services import audit, contest_standings
from app.services.source_validation import encode_source, require_problem_version, validate_source

settings = get_settings()

SCOPE_SUBMIT = "submit.practice"
SCOPE_REJUDGE = "rejudge"


def _field_error(field: str, message: str) -> AppError:
    return AppError(
        "VALIDATION_ERROR", "字段校验失败", 422, {"fields": [{"field": field, "message": message}]}
    )


def submission_request_hash(
    problem_id: str, language_key: str, source_code: str, problem_version_id: int | None = None
) -> str:
    """规范请求哈希：scope + 路由模板 + 全部请求字段 + 源码原始字节摘要（§1.7）。"""
    source_digest = hashlib.sha256(encode_source(source_code)).hexdigest()
    canonical = "|".join(
        [
            SCOPE_SUBMIT,
            "/submissions",
            f"problem_id={problem_id}",
            f"language_key={language_key}",
            f"source_sha256={source_digest}",
        ]
    )
    if problem_version_id is not None:
        canonical += f"|problem_version_id={problem_version_id}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def rejudge_request_hash(submission_id: int, reason: str | None) -> str:
    canonical = "|".join(
        [
            SCOPE_REJUDGE,
            f"/admin/submissions/{submission_id}/rejudge",
            f"submission_id={submission_id}",
            f"reason={reason or ''}",
        ]
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_idempotency_key(value: str | None) -> str:
    if not value:
        raise AppError("IDEMPOTENCY_KEY_REQUIRED", "缺少 Idempotency-Key 请求头", 422)
    if not 8 <= len(value) <= 128 or not all(32 <= ord(ch) < 127 for ch in value):
        raise AppError("IDEMPOTENCY_KEY_REQUIRED", "Idempotency-Key 长度或字符无效", 422)
    return value


async def _lock_user(db: AsyncSession, user_id: int, scope: str) -> None:
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"idem:{scope}:{user_id}"))))


async def _find_record(
    db: AsyncSession, user_id: int, scope: str, key: str
) -> IdempotencyRecord | None:
    return (
        await db.execute(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == user_id,
                IdempotencyRecord.scope == scope,
                IdempotencyRecord.idempotency_key == key,
            )
        )
    ).scalar_one_or_none()


def _record_conflict(record: IdempotencyRecord, request_hash: str) -> None:
    if record.request_hash != request_hash:
        raise AppError("IDEMPOTENCY_KEY_CONFLICT", "相同幂等键的请求内容不一致", 409)


async def _pending_count(db: AsyncSession, user_id: int) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(Submission)
            .join(JudgeRun, JudgeRun.id == Submission.current_run_id)
            .where(Submission.user_id == user_id, JudgeRun.state != "FINISHED")
        )
    ).scalar_one()


def accepted_payload(submission: Submission, run: JudgeRun, language_key: str) -> dict[str, Any]:
    return SubmissionAccepted(
        submission_id=submission.id,
        context=submission.context,  # type: ignore[arg-type]
        problem_id=submission.problem_id,
        language_key=language_key,
        state=run.state,  # type: ignore[arg-type]
        verdict=run.verdict,  # type: ignore[arg-type]
        current_run_id=run.id,
        generation=run.generation,
        submitted_at=submission.submitted_at,
        location=f"/submissions/{submission.id}",
    ).model_dump(mode="json")


async def accept_practice_submission(
    db: AsyncSession,
    user: User,
    *,
    problem_id: str,
    language_key: str,
    source_code: str,
    idempotency_key: str,
    problem_version_id: int | None = None,
) -> SubmissionAccepted:
    user_id = user.id
    request_hash = submission_request_hash(
        problem_id, language_key, source_code, problem_version_id
    )
    replay = await _find_record(db, user.id, SCOPE_SUBMIT, idempotency_key)
    if replay is not None:
        _record_conflict(replay, request_hash)
        return SubmissionAccepted.model_validate(replay.response)

    await _lock_user(db, user.id, SCOPE_SUBMIT)
    replay = await _find_record(db, user.id, SCOPE_SUBMIT, idempotency_key)
    if replay is not None:
        _record_conflict(replay, request_hash)
        return SubmissionAccepted.model_validate(replay.response)

    try:
        problem_id_int = parse_positive_big_id(problem_id)
    except ValueError:
        raise _field_error("problem_id", "题目编号格式无效") from None

    problem = (
        await db.execute(
            select(Problem).where(
                Problem.id == problem_id_int,
                Problem.visibility == "public",
                Problem.status == "published",
                Problem.published_version_id.is_not(None),
            )
        )
    ).scalar_one_or_none()
    if problem is None:
        raise AppError("PROBLEM_NOT_PUBLISHED", "题目不存在或未发布", 404)
    version = (
        await db.execute(
            select(ProblemVersion).where(
                ProblemVersion.id == problem.published_version_id,
                ProblemVersion.status == "published",
            )
        )
    ).scalar_one_or_none()
    if version is None:
        raise AppError("PROBLEM_NOT_PUBLISHED", "题目不存在或未发布", 404)

    require_problem_version(problem_version_id, version.id)
    if not supports_language(language_key) or language_key not in (version.allowed_languages or []):
        raise AppError("LANGUAGE_NOT_ALLOWED", "该语言不在题目允许范围内", 422)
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

    await enforce_rate_limit(f"submit:u:{user.id}:minute", settings.submit_rate_per_minute, 60)
    if settings.submit_min_interval_ms > 0:
        await enforce_rate_limit(
            f"submit:u:{user.id}:interval",
            1,
            max(1, (settings.submit_min_interval_ms + 999) // 1000),
        )
    if await _pending_count(db, user.id) >= settings.submit_pending_limit:
        raise AppError("PENDING_LIMIT_REACHED", "待判提交数已达上限", 429)

    now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    submission = Submission(
        user_id=user.id,
        problem_id=problem.id,
        problem_version_id=version.id,
        language_profile_id=profile.id,
        source_code=source_code,
        context="practice",
        scope=SCOPE_SUBMIT,
        is_official=True,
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
    db.add(
        IdempotencyRecord(
            user_id=user.id,
            scope=SCOPE_SUBMIT,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            response=payload,
        )
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        existing = await _find_record(db, user_id, SCOPE_SUBMIT, idempotency_key)
        if existing is not None:
            _record_conflict(existing, request_hash)
            return SubmissionAccepted.model_validate(existing.response)
        raise exc
    return SubmissionAccepted.model_validate(payload)


def run_info(run: JudgeRun) -> RunInfo:
    return RunInfo(
        id=run.id,
        generation=run.generation,
        state=run.state,  # type: ignore[arg-type]
        verdict=run.verdict,  # type: ignore[arg-type]
        attempt_count=run.attempt_count,
        queued_at=run.queued_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        max_cpu_ms=run.max_cpu_ms,
        max_memory_bytes=run.max_memory_bytes,
        total_cpu_ms=run.total_cpu_ms,
    )


async def load_submission(db: AsyncSession, submission_id: int) -> Submission | None:
    return (
        await db.execute(select(Submission).where(Submission.id == submission_id))
    ).scalar_one_or_none()


async def load_runs(db: AsyncSession, submission_id: int) -> list[JudgeRun]:
    return list(
        (
            await db.execute(
                select(JudgeRun)
                .where(JudgeRun.submission_id == submission_id)
                .order_by(JudgeRun.generation)
            )
        )
        .scalars()
        .all()
    )


async def summary_for(
    db: AsyncSession, submission: Submission, current: JudgeRun
) -> SubmissionSummary:
    user = await db.get(User, submission.user_id)
    problem = await db.get(Problem, submission.problem_id)
    profile = await db.get(LanguageProfile, submission.language_profile_id)
    effective = (
        await db.get(JudgeRun, submission.effective_run_id) if submission.effective_run_id else None
    )
    contest_label = None
    if submission.contest_problem_id is not None:
        contest_label = (
            await db.execute(
                select(ContestProblem.label).where(
                    ContestProblem.id == submission.contest_problem_id
                )
            )
        ).scalar_one_or_none()
    source_run = effective or current
    assert user is not None and problem is not None and profile is not None
    return SubmissionSummary(
        id=submission.id,
        user=SubmissionUser(id=user.id, username=user.username, nickname=user.nickname),
        problem=SubmissionProblem(id=problem.id, slug=problem.slug, title=problem.title),
        contest_id=submission.contest_id,
        contest_label=contest_label,
        language_key=profile.language_key,
        state=current.state,  # type: ignore[arg-type]
        verdict=current.verdict,  # type: ignore[arg-type]
        effective_verdict=effective.verdict if effective else None,  # type: ignore[arg-type]
        cpu_ms=source_run.max_cpu_ms,
        memory_bytes=source_run.max_memory_bytes,
        is_official=submission.is_official,
        submitted_at=submission.submitted_at,
    )


async def summaries_for(
    db: AsyncSession, rows: list[tuple[Submission, JudgeRun]]
) -> list[SubmissionSummary]:
    """列表批量摘要：固定 4–5 次查询，避免逐行 N+1（P7 压测）。"""
    if not rows:
        return []
    user_ids = {submission.user_id for submission, _ in rows}
    problem_ids = {submission.problem_id for submission, _ in rows}
    profile_ids = {submission.language_profile_id for submission, _ in rows}
    run_ids = {submission.effective_run_id for submission, _ in rows if submission.effective_run_id}
    contest_problem_ids = {
        submission.contest_problem_id
        for submission, _ in rows
        if submission.contest_problem_id is not None
    }

    users = {
        user.id: user
        for user in (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars()
    }
    problems = {
        problem.id: problem
        for problem in (
            await db.execute(select(Problem).where(Problem.id.in_(problem_ids)))
        ).scalars()
    }
    profiles = {
        profile.id: profile
        for profile in (
            await db.execute(select(LanguageProfile).where(LanguageProfile.id.in_(profile_ids)))
        ).scalars()
    }
    effective_runs = (
        {
            run.id: run
            for run in (
                await db.execute(select(JudgeRun).where(JudgeRun.id.in_(run_ids)))
            ).scalars()
        }
        if run_ids
        else {}
    )
    contest_labels = (
        {
            row[0]: row[1]
            for row in await db.execute(
                select(ContestProblem.id, ContestProblem.label).where(
                    ContestProblem.id.in_(contest_problem_ids)
                )
            )
        }
        if contest_problem_ids
        else {}
    )

    items: list[SubmissionSummary] = []
    for submission, current in rows:
        user = users.get(submission.user_id)
        problem = problems.get(submission.problem_id)
        profile = profiles.get(submission.language_profile_id)
        if user is None or problem is None or profile is None:
            continue
        effective = effective_runs.get(submission.effective_run_id or 0)
        source_run = effective or current
        items.append(
            SubmissionSummary(
                id=submission.id,
                user=SubmissionUser(id=user.id, username=user.username, nickname=user.nickname),
                problem=SubmissionProblem(id=problem.id, slug=problem.slug, title=problem.title),
                contest_id=submission.contest_id,
                contest_label=contest_labels.get(submission.contest_problem_id or 0),
                language_key=profile.language_key,
                state=current.state,  # type: ignore[arg-type]
                verdict=current.verdict,  # type: ignore[arg-type]
                effective_verdict=effective.verdict if effective else None,  # type: ignore[arg-type]
                cpu_ms=source_run.max_cpu_ms,
                memory_bytes=source_run.max_memory_bytes,
                is_official=submission.is_official,
                submitted_at=submission.submitted_at,
            )
        )
    return items


async def detail_for(
    db: AsyncSession, submission: Submission, current: JudgeRun, *, is_author_or_admin: bool
) -> SubmissionDetail:
    summary = await summary_for(db, submission, current)
    effective = (
        await db.get(JudgeRun, submission.effective_run_id) if submission.effective_run_id else None
    )
    cases: list[CaseResult] = []
    if is_author_or_admin and current.state != "QUEUED":
        rows = (
            await db.execute(
                select(JudgeCaseResult, TestCase.case_key)
                .join(TestCase, TestCase.id == JudgeCaseResult.test_case_id)
                .where(JudgeCaseResult.run_id == current.id)
                .order_by(JudgeCaseResult.ordinal)
            )
        ).all()
        cases = [
            CaseResult(
                ordinal=result.ordinal,
                case_id=case_key,
                verdict=result.verdict,  # type: ignore[arg-type]
                cpu_ms=result.cpu_ms,
                wall_ms=result.wall_ms,
                memory_bytes=result.memory_bytes,
                exit_code=result.exit_code,
                signal=result.signal,
            )
            for result, case_key in rows
        ]
    return SubmissionDetail(
        **summary.model_dump(),
        problem_version={
            "id": str(submission.problem_version_id),
            "version_no": int(await _version_no(db, submission.problem_version_id)),
        },
        current_run=run_info(current),
        effective_run=run_info(effective) if effective else None,
        rejudging=bool(
            current.state != "FINISHED"
            and submission.effective_run_id is not None
            and submission.effective_run_id != current.id
        ),
        case_results=cases,
        compile_log=current.compile_log if is_author_or_admin else None,
        compile_log_truncated=current.compile_log_truncated if is_author_or_admin else False,
        internal_error_code=current.internal_error_code if is_author_or_admin else None,
    )


async def _version_no(db: AsyncSession, version_id: int) -> int:
    version = await db.get(ProblemVersion, version_id)
    return version.version_no if version else 0


async def create_rejudge_run(
    db: AsyncSession,
    *,
    submission_id: int,
    actor_id: int,
    reason: str | None,
    request_id: str | None,
    audit_action: str = "submission.rejudge",
) -> tuple[Submission, JudgeRun, JudgeRun]:
    """在调用方事务内创建新一代 run；不提交，供单次与批量重判复用。"""
    submission = (
        await db.execute(select(Submission).where(Submission.id == submission_id).with_for_update())
    ).scalar_one_or_none()
    if submission is None:
        raise AppError("NOT_FOUND", "提交不存在", 404)
    if submission.current_run_id is None:
        raise AppError("REJUDGE_IN_PROGRESS", "当前评测尚未完成", 409)
    current = (
        await db.execute(
            select(JudgeRun).where(JudgeRun.id == submission.current_run_id).with_for_update()
        )
    ).scalar_one_or_none()
    if current is None or current.state != "FINISHED":
        raise AppError("REJUDGE_IN_PROGRESS", "当前评测尚未完成", 409)

    now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    new_run = JudgeRun(
        submission_id=submission.id,
        generation=current.generation + 1,
        problem_version_id=submission.problem_version_id,
        language_profile_id=submission.language_profile_id,
        state="QUEUED",
        queued_at=now,
    )
    db.add(new_run)
    await db.flush()
    db.add(OutboxEvent(run_id=new_run.id, dispatch_seq=1, available_at=now))
    submission.current_run_id = new_run.id
    await audit.record(
        db,
        actor_id=actor_id,
        action=audit_action,
        object_type="submission",
        object_id=submission.id,
        summary=f"generation {current.generation} -> {new_run.generation}",
        reason=reason,
        request_id=request_id,
    )
    await db.flush()
    return submission, current, new_run


async def rejudge(
    db: AsyncSession,
    admin: User,
    *,
    submission_id: int,
    idempotency_key: str,
    reason: str | None,
    request_id: str | None = None,
) -> RejudgeAccepted:
    actor_id = admin.id
    request_hash = rejudge_request_hash(submission_id, reason)
    replay = await _find_record(db, actor_id, SCOPE_REJUDGE, idempotency_key)
    if replay is not None:
        _record_conflict(replay, request_hash)
        return RejudgeAccepted.model_validate(replay.response)

    await _lock_user(db, actor_id, SCOPE_REJUDGE)
    replay = await _find_record(db, actor_id, SCOPE_REJUDGE, idempotency_key)
    if replay is not None:
        _record_conflict(replay, request_hash)
        return RejudgeAccepted.model_validate(replay.response)

    submission, current, new_run = await create_rejudge_run(
        db,
        submission_id=submission_id,
        actor_id=actor_id,
        reason=reason,
        request_id=request_id,
    )
    contest_id = submission.contest_id
    payload = RejudgeAccepted(
        submission_id=submission.id,
        previous_generation=current.generation,
        generation=new_run.generation,
        run_id=new_run.id,
        state="QUEUED",
        effective_run_id=submission.effective_run_id,
        queued_at=new_run.queued_at,
        location=f"/submissions/{submission.id}",
    ).model_dump(mode="json")
    db.add(
        IdempotencyRecord(
            user_id=actor_id,
            scope=SCOPE_REJUDGE,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            response=payload,
        )
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        existing = await _find_record(db, actor_id, SCOPE_REJUDGE, idempotency_key)
        if existing is not None:
            _record_conflict(existing, request_hash)
            return RejudgeAccepted.model_validate(existing.response)
        raise exc
    if contest_id is not None:
        await contest_standings.invalidate_contest_standings(contest_id)
    return RejudgeAccepted.model_validate(payload)


async def acknowledge_system_error(
    db: AsyncSession,
    admin: User,
    *,
    run_id: int,
    reason: str,
    request_id: str | None = None,
) -> SystemErrorAckResponse:
    run = (
        await db.execute(select(JudgeRun).where(JudgeRun.id == run_id).with_for_update())
    ).scalar_one_or_none()
    if run is None:
        raise AppError("NOT_FOUND", "评测运行不存在", 404)
    if run.verdict != "SE":
        raise AppError("NOT_SYSTEM_ERROR", "该运行不是系统错误", 409)
    now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    run.se_acknowledged_at = now
    run.se_acknowledged_by = admin.id
    run.se_acknowledgement_reason = reason
    submission = await db.get(Submission, run.submission_id)
    await audit.record(
        db,
        actor_id=admin.id,
        action="judge_run.acknowledge_system_error",
        object_type="judge_run",
        object_id=run.id,
        summary="确认系统错误已人工处理",
        reason=reason,
        request_id=request_id,
    )
    await db.commit()
    if submission is not None and submission.contest_id is not None:
        await contest_standings.invalidate_contest_standings(submission.contest_id)
    return SystemErrorAckResponse(
        run_id=run.id,
        acknowledged_by=admin.id,
        acknowledged_at=now,
        reason=reason,
    )


__all__ = [
    "accept_practice_submission",
    "acknowledge_system_error",
    "create_rejudge_run",
    "rejudge",
    "load_submission",
    "load_runs",
    "detail_for",
    "summary_for",
    "summaries_for",
    "run_info",
    "validate_idempotency_key",
]
