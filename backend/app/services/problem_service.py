"""题目/版本业务服务（API_CONTRACT §10、§12.1–12.2、§4）。

状态机：版本 ``draft → publish → published``（发布后不可变）；题目
``draft → published → archived``，发布仅通过版本 publish 联动。
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, datetime
from itertools import count, islice
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import storage
from app.core.config import get_settings
from app.core.errors import AppError
from app.judge.budget import estimate_worst_case
from app.judge.execution import supports_language
from app.models import (
    LanguageProfile,
    Problem,
    ProblemTag,
    ProblemVersion,
    Tag,
    TestSuite,
)
from app.schemas.problem import (
    AdminProblemDetail,
    AdminVersionDetail,
    AdminVersionSummary,
    Checker,
    CreateProblemRequest,
    CreateVersionRequest,
    Difficulty,
    Limits,
    ProblemBatchAction,
    PublishProblemEditRequest,
    Sample,
    SampleInput,
    UpdateProblemRequest,
    UpdateVersionRequest,
    Visibility,
)
from app.schemas.problem import (
    Tag as TagDto,
)
from app.services import attachments, audit, featured_lists
from app.services.statement_layout import embedded_samples, sample_marker_error

#: V1 固定语言（§2 language_key）
AVAILABLE_LANGUAGES = ("cpp17", "python3", "java21")
#: 发布预算边界（§10.1「预算不超限」；[可逆] 默认值）
LIMIT_RANGES: dict[str, tuple[int, int]] = {
    "cpu_ms": (100, 60000),
    "wall_ms": (100, 60000),
    "memory_bytes": (1048576, 1073741824),
    "output_bytes": (1024, 67108864),
}
DEFAULT_LIMITS = Limits()
DEFAULT_LANGUAGES = ["cpp17", "python3"]
DEFAULT_SAMPLES: list[dict[str, Any]] = []
_SLUG_MAX_LENGTH = 64


def _now() -> datetime:
    return datetime.now(UTC)


def _field_error(field: str, message: str) -> AppError:
    return AppError(
        "VALIDATION_ERROR", "字段校验失败", 422, {"fields": [{"field": field, "message": message}]}
    )


def _conflict(code: str, message: str) -> AppError:
    return AppError(code, message, 409)


async def _lock_problem(db: AsyncSession, problem_id: int) -> Problem:
    """按统一锁顺序取得 Problem 行锁，并刷新 identity map 中的旧值。"""
    result = await db.execute(
        select(Problem)
        .where(Problem.id == problem_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    problem = result.scalar_one_or_none()
    if problem is None:
        raise AppError("NOT_FOUND", "题目不存在", 404)
    return problem


async def _lock_version(
    db: AsyncSession, version_id: int, *, problem_id: int | None = None
) -> ProblemVersion:
    """取得 ProblemVersion 行锁并刷新（PATCH/publish 必须以数据库当前状态判断）。"""
    query = select(ProblemVersion).where(ProblemVersion.id == version_id)
    if problem_id is not None:
        query = query.where(ProblemVersion.problem_id == problem_id)
    result = await db.execute(query.with_for_update().execution_options(populate_existing=True))
    version = result.scalar_one_or_none()
    if version is None:
        raise AppError("NOT_FOUND", "题目的草稿不存在", 404)
    return version


async def _version_problem_id(db: AsyncSession, version_id: int) -> int:
    return (
        await db.execute(select(ProblemVersion.problem_id).where(ProblemVersion.id == version_id))
    ).scalar_one()


def normalize_tags(names: list[str]) -> list[str]:
    """去空白、按 casefold 去重、校验长度（上限 8 个由 DTO 保证）。"""
    out: list[str] = []
    seen: set[str] = set()
    for raw in names:
        name = raw.strip()
        if not name:
            raise _field_error("tags", "标签不能为空")
        if len(name) > 32:
            raise _field_error("tags", f"标签长度不能超过 32：{name}")
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(name)
    return out


async def resolve_tags(db: AsyncSession, names: list[str]) -> list[Tag]:
    normalized = normalize_tags(names)
    if not normalized:
        return []
    result = await db.execute(select(Tag).where(Tag.name.in_(normalized)))
    found = {t.name: t for t in result.scalars()}
    for name in normalized:
        if name not in found:
            tag = Tag(name=name)
            db.add(tag)
            await db.flush()
            found[name] = tag
    return [found[n] for n in normalized]


async def tags_for_problems(db: AsyncSession, problem_ids: list[int]) -> dict[int, list[Tag]]:
    if not problem_ids:
        return {}
    rows = (
        await db.execute(
            select(ProblemTag.problem_id, Tag)
            .join(Tag, Tag.id == ProblemTag.tag_id)
            .where(ProblemTag.problem_id.in_(problem_ids))
            .order_by(Tag.id)
        )
    ).all()
    mapping: dict[int, list[Tag]] = {pid: [] for pid in problem_ids}
    for pid, tag in rows:
        mapping[pid].append(tag)
    return mapping


async def _replace_tags(db: AsyncSession, problem: Problem, names: list[str]) -> None:
    tags = await resolve_tags(db, names)
    await db.execute(delete(ProblemTag).where(ProblemTag.problem_id == problem.id))
    for tag in tags:
        db.add(ProblemTag(problem_id=problem.id, tag_id=tag.id))


def import_slug_candidates(slug: str) -> Iterator[str]:
    """Generate alternatives in order, starting immediately after the requested slug."""
    match = re.search(r"[0-9]+$", slug)
    if match is not None:
        prefix = slug[: match.start()]
        digits = match.group()
        for number in count(int(digits) + 1):
            suffix = str(number).zfill(len(digits))
            if len(suffix) > _SLUG_MAX_LENGTH:
                break
            yield prefix[: _SLUG_MAX_LENGTH - len(suffix)] + suffix
    for number in count(2):
        suffix = f"-{number}"
        yield slug[: _SLUG_MAX_LENGTH - len(suffix)] + suffix


async def _insert_problem(
    db: AsyncSession, body: CreateProblemRequest, slug: str, actor_id: int | None
) -> Problem | None:
    return await db.scalar(
        insert(Problem)
        .values(
            slug=slug,
            title=body.title,
            difficulty=body.difficulty,
            visibility=body.visibility,
            status="draft",
            created_by=actor_id,
        )
        .on_conflict_do_nothing(constraint="uq_problems_slug")
        .returning(Problem)
    )


async def _insert_with_next_slug(
    db: AsyncSession, body: CreateProblemRequest, actor_id: int | None
) -> Problem:
    candidates = import_slug_candidates(body.slug)
    while True:
        group = tuple(islice(candidates, 64))
        occupied = set(await db.scalars(select(Problem.slug).where(Problem.slug.in_(group))))
        for slug in group:
            if slug not in occupied:
                problem = await _insert_problem(db, body, slug, actor_id)
                if problem is not None:
                    return problem


async def create_problem(
    db: AsyncSession,
    *,
    body: CreateProblemRequest,
    actor_id: int | None,
    request_id: str | None,
    advance_slug: bool = False,
) -> Problem:
    problem = await _insert_problem(db, body, body.slug, actor_id)
    if problem is None:
        if not advance_slug:
            raise _field_error("slug", "slug 已存在")
        problem = await _insert_with_next_slug(db, body, actor_id)
    version = ProblemVersion(
        problem_id=problem.id,
        version_no=1,
        status="draft",
        statement_md="",
        input_spec_md="",
        output_spec_md="",
        hint_md=None,
        samples=list(DEFAULT_SAMPLES),
        limits=DEFAULT_LIMITS.model_dump(),
        checker="tokens",
        allowed_languages=list(DEFAULT_LANGUAGES),
    )
    db.add(version)
    await _replace_tags(db, problem, body.tags)
    await audit.record(
        db,
        actor_id=actor_id,
        action="problem.create",
        object_type="problem",
        object_id=problem.id,
        summary=f"创建题目 {problem.slug}（{problem.title}）",
        request_id=request_id,
    )
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise _field_error("slug", "slug 已存在") from exc
    return problem


async def patch_problem(
    db: AsyncSession,
    *,
    problem: Problem,
    body: UpdateProblemRequest,
    actor_id: int | None,
    request_id: str | None,
) -> Problem:
    # 行锁 + populate_existing：并发修改/归档以数据库当前值为准
    problem = await _lock_problem(db, problem.id)
    return await _patch_problem_locked(
        db, problem=problem, body=body, actor_id=actor_id, request_id=request_id
    )


async def _patch_problem_locked(
    db: AsyncSession,
    *,
    problem: Problem,
    body: UpdateProblemRequest,
    actor_id: int | None,
    request_id: str | None,
) -> Problem:
    fields = body.model_fields_set
    if "slug" in fields and body.slug is not None and body.slug != problem.slug:
        taken = await db.execute(
            select(Problem.id).where(Problem.slug == body.slug, Problem.id != problem.id)
        )
        if taken.scalar_one_or_none() is not None:
            raise _field_error("slug", "slug 已存在")
        problem.slug = body.slug
    if "title" in fields and body.title is not None:
        problem.title = body.title
    if "difficulty" in fields and body.difficulty is not None:
        problem.difficulty = body.difficulty
    if "visibility" in fields and body.visibility is not None:
        problem.visibility = body.visibility
    if "tags" in fields and body.tags is not None:
        await _replace_tags(db, problem, body.tags)
    await audit.record(
        db,
        actor_id=actor_id,
        action="problem.update",
        object_type="problem",
        object_id=problem.id,
        summary=f"更新题目 {problem.slug} 字段：{sorted(fields)}",
        request_id=request_id,
    )
    await db.flush()
    return problem


async def update_problem_state(
    db: AsyncSession,
    *,
    problem_id: int,
    action: ProblemBatchAction,
    actor_id: int,
    request_id: str | None,
) -> None:
    problem = await _lock_problem(db, problem_id)
    if action == "archive":
        await _archive_problem_locked(db, problem=problem, actor_id=actor_id, request_id=request_id)
    elif problem.status == "archived":
        raise _conflict("PROBLEM_ARCHIVED", "该题目已归档")
    elif problem.visibility != action:
        await _patch_problem_locked(
            db,
            problem=problem,
            body=UpdateProblemRequest(visibility=action),
            actor_id=actor_id,
            request_id=request_id,
        )


async def create_version(
    db: AsyncSession,
    *,
    problem: Problem,
    body: CreateVersionRequest,
    actor_id: int | None,
    request_id: str | None,
) -> ProblemVersion:
    """在存储写锁与 Problem 行锁内创建草稿（并发创建恰好一个成功）。"""
    async with storage.storage_write_lock():
        problem = await _lock_problem(db, problem.id)
        return await _create_version_locked(
            db, problem=problem, body=body, actor_id=actor_id, request_id=request_id
        )


async def _create_version_locked(
    db: AsyncSession,
    *,
    problem: Problem,
    body: CreateVersionRequest,
    actor_id: int | None,
    request_id: str | None,
) -> ProblemVersion:
    draft = await db.execute(
        select(ProblemVersion).where(
            ProblemVersion.problem_id == problem.id, ProblemVersion.status == "draft"
        )
    )
    if draft.scalar_one_or_none() is not None:
        raise _conflict("DRAFT_ALREADY_EXISTS", "该题目已存在草稿版本")

    source: ProblemVersion | None = None
    if problem.published_version_id is not None:
        source = await db.get(ProblemVersion, problem.published_version_id)

    max_no = await db.execute(
        select(func.max(ProblemVersion.version_no)).where(ProblemVersion.problem_id == problem.id)
    )
    next_no = (max_no.scalar_one_or_none() or 0) + 1

    if source is not None:
        version = ProblemVersion(
            problem_id=problem.id,
            version_no=next_no,
            status="draft",
            statement_md=source.statement_md,
            input_spec_md=source.input_spec_md,
            output_spec_md=source.output_spec_md,
            hint_md=source.hint_md,
            samples=list(source.samples),
            limits=dict(source.limits),
            checker=source.checker,
            allowed_languages=list(source.allowed_languages),
            test_suite_id=source.test_suite_id,
            change_note=body.change_note,
        )
    else:
        version = ProblemVersion(
            problem_id=problem.id,
            version_no=next_no,
            status="draft",
            statement_md="",
            input_spec_md="",
            output_spec_md="",
            hint_md=None,
            samples=list(DEFAULT_SAMPLES),
            limits=DEFAULT_LIMITS.model_dump(),
            checker="tokens",
            allowed_languages=list(DEFAULT_LANGUAGES),
            change_note=body.change_note,
        )
    db.add(version)
    await db.flush()
    if source is not None:
        await attachments.clone_attachments(db, source.id, version.id)
    await audit.record(
        db,
        actor_id=actor_id,
        action="version.create",
        object_type="problem_version",
        object_id=version.id,
        summary=f"题目 {problem.slug} 新建草稿版本 v{next_no}",
        request_id=request_id,
    )
    return version


async def patch_version(
    db: AsyncSession,
    *,
    version: ProblemVersion,
    body: UpdateVersionRequest,
    actor_id: int | None,
    request_id: str | None,
) -> ProblemVersion:
    """在存储写锁 + Problem/Version 行锁内编辑草稿。

    锁后按数据库当前行刷新：迟到的 PATCH 在版本已发布后返回 409，
    不会把旧内存状态写回已发布版本。
    """
    async with storage.storage_write_lock():
        await _lock_problem(db, await _version_problem_id(db, version.id))
        version = await _lock_version(db, version.id)
        return await _patch_version_locked(
            db, version=version, body=body, actor_id=actor_id, request_id=request_id
        )


async def _patch_version_locked(
    db: AsyncSession,
    *,
    version: ProblemVersion,
    body: UpdateVersionRequest,
    actor_id: int | None,
    request_id: str | None,
) -> ProblemVersion:
    if version.status != "draft":
        raise _conflict("VERSION_NOT_DRAFT", "已发布版本不可编辑")
    fields = body.model_fields_set
    samples = body.samples
    if fields & {"statement_md", "samples"}:
        statement = body.statement_md if body.statement_md is not None else version.statement_md
        try:
            inline = embedded_samples(statement)
            if inline:
                if samples is not None and samples != inline:
                    raise ValueError("样例已在题面定义，请直接修改题面中的样例")
                samples = inline
            elif samples is None and statement != version.statement_md:
                if embedded_samples(version.statement_md):
                    samples = []
        except ValueError as exc:
            raise _field_error("statement_md", str(exc)) from exc

    # R4：Markdown 字段保存原始源文，HTML 清洗由前端统一渲染入口完成
    if "statement_md" in fields and body.statement_md is not None:
        if error := sample_marker_error(body.statement_md):
            raise _field_error("statement_md", error)
        version.statement_md = body.statement_md
    if "input_spec_md" in fields and body.input_spec_md is not None:
        version.input_spec_md = body.input_spec_md
    if "output_spec_md" in fields and body.output_spec_md is not None:
        version.output_spec_md = body.output_spec_md
    if "hint_md" in fields:
        version.hint_md = body.hint_md
    if samples is not None:
        version.samples = _dump_samples(samples)
    if "limits" in fields and body.limits is not None:
        version.limits = body.limits.model_dump()
    if "checker" in fields and body.checker is not None:
        version.checker = body.checker
    if "allowed_languages" in fields and body.allowed_languages is not None:
        version.allowed_languages = list(body.allowed_languages)
    if "test_suite_id" in fields:
        if body.test_suite_id is None:
            version.test_suite_id = None
        else:
            suite = await db.get(TestSuite, body.test_suite_id)
            if suite is None:
                raise _field_error("test_suite_id", "测试集不存在")
            version.test_suite_id = suite.id
    if "change_note" in fields:
        version.change_note = body.change_note

    await audit.record(
        db,
        actor_id=actor_id,
        action="version.update",
        object_type="problem_version",
        object_id=version.id,
        summary=f"编辑版本 v{version.version_no}：{sorted(fields)}",
        request_id=request_id,
    )
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise _field_error("test_suite_id", "测试集不存在") from exc
    return version


def collect_publish_errors(version: ProblemVersion) -> list[dict[str, str]]:
    """发布前校验（§10.1）：全部失败项一次返回。"""
    errors: list[dict[str, str]] = []

    def add(code: str, message: str, path: str | None = None) -> None:
        err: dict[str, str] = {"code": code, "message": message}
        if path is not None:
            err["path"] = path
        errors.append(err)

    if not version.statement_md.strip():
        add("STATEMENT_EMPTY", "题面不能为空", "statement_md")
    elif marker_error := sample_marker_error(version.statement_md):
        add("SAMPLE_MARKER_INVALID", marker_error, "statement_md")
    else:
        try:
            inline = embedded_samples(version.statement_md)
            if inline and version.samples != _dump_samples(inline):
                add("SAMPLE_BLOCK_INVALID", "题面样例待同步，请重新编辑并发布", "statement_md")
        except ValueError as exc:
            add("SAMPLE_BLOCK_INVALID", str(exc), "statement_md")
    if version.test_suite_id is None:
        add("TEST_SUITE_REQUIRED", "发布前必须绑定测试数据包", "test_suite_id")
    langs = version.allowed_languages or []
    unavailable = [
        lang for lang in langs if lang not in AVAILABLE_LANGUAGES or not supports_language(lang)
    ]
    if not langs:
        add("LANGUAGE_UNAVAILABLE", "至少选择一种可用的评测语言。", "allowed_languages")
    elif unavailable:
        add(
            "LANGUAGE_UNAVAILABLE",
            f"当前环境不支持 {', '.join(unavailable)}。",
            "allowed_languages",
        )
    limits = version.limits or {}
    for field_name, (low, high) in LIMIT_RANGES.items():
        value = limits.get(field_name)
        if not isinstance(value, int) or not (low <= value <= high):
            add(
                "LIMIT_OUT_OF_RANGE",
                f"当前值为 {value}，允许范围为 {low} 至 {high}。",
                f"limits.{field_name}",
            )
    return errors


async def publish_version(
    db: AsyncSession,
    *,
    version: ProblemVersion,
    actor_id: int | None,
    request_id: str | None,
) -> ProblemVersion:
    """在存储写锁 + Problem/Version 行锁内发布；锁后校验数据库当前内容。"""
    async with storage.storage_write_lock():
        await _lock_problem(db, await _version_problem_id(db, version.id))
        version = await _lock_version(db, version.id)
        return await _publish_version_locked(
            db, version=version, actor_id=actor_id, request_id=request_id
        )


async def publish_problem_edit(
    db: AsyncSession,
    *,
    problem_id: int,
    body: PublishProblemEditRequest,
    actor_id: int,
    request_id: str | None,
) -> tuple[Problem, ProblemVersion]:
    """应用整页编辑，调用方持有存储写锁直至事务提交。"""
    problem = await _lock_problem(db, problem_id)
    if problem.status == "archived":
        raise _conflict("PROBLEM_ARCHIVED", "该题目已归档")

    draft_id = await db.scalar(
        select(ProblemVersion.id).where(
            ProblemVersion.problem_id == problem.id, ProblemVersion.status == "draft"
        )
    )
    base_id = draft_id if draft_id is not None else problem.published_version_id
    base_status = "draft" if draft_id is not None else "published"
    if body.base_version_id != base_id or body.base_version_status != base_status:
        raise _conflict("PROBLEM_EDIT_CONFLICT", "题目已被更新，请对照最新内容后再发布")

    problem = await patch_problem(
        db, problem=problem, body=body.problem, actor_id=actor_id, request_id=request_id
    )
    if draft_id is None:
        version = await _create_version_locked(
            db,
            problem=problem,
            body=CreateVersionRequest(),
            actor_id=actor_id,
            request_id=request_id,
        )
    else:
        version = await _lock_version(db, draft_id, problem_id=problem_id)
    await _patch_version_locked(
        db, version=version, body=body.version, actor_id=actor_id, request_id=request_id
    )
    if body.attachments is not None:
        await attachments.change_attachments(
            db, version.id, attachments.decode_uploads(body.attachments), body.attachments.remove
        )
    if body.featured_list_ids is not None:
        await featured_lists.set_featured_lists(db, problem.id, body.featured_list_ids)
    await _publish_version_locked(db, version=version, actor_id=actor_id, request_id=request_id)
    return problem, version


async def publish_first_version(
    db: AsyncSession,
    *,
    problem_id: int,
    version_id: int,
    visibility: Visibility | None,
    actor_id: int,
    request_id: str | None,
) -> None:
    """发布选中的首个草稿。调用方持有存储写锁直至该题事务结束。"""
    problem = await _lock_problem(db, problem_id)
    if problem.status != "draft" or problem.published_version_id is not None:
        raise _conflict("PROBLEM_NOT_DRAFT", "题目已发布或已归档")
    version = await _lock_version(db, version_id, problem_id=problem_id)
    await _publish_version_locked(db, version=version, actor_id=actor_id, request_id=request_id)
    if visibility is not None and visibility != problem.visibility:
        await patch_problem(
            db,
            problem=problem,
            body=UpdateProblemRequest(visibility=visibility),
            actor_id=actor_id,
            request_id=request_id,
        )


async def _publish_version_locked(
    db: AsyncSession,
    *,
    version: ProblemVersion,
    actor_id: int | None,
    request_id: str | None,
) -> ProblemVersion:
    if version.status != "draft":
        raise _conflict("VERSION_NOT_DRAFT", "该版本已发布")
    suite = None
    if version.test_suite_id is not None:
        suite = await db.get(TestSuite, version.test_suite_id)
        if suite is None:
            _raise_publish(
                [
                    {
                        "code": "TEST_SUITE_NOT_FOUND",
                        "message": "测试集不存在",
                        "path": "test_suite_id",
                    }
                ]
            )
        elif suite.case_count < 1:
            _raise_publish(
                [
                    {
                        "code": "TEST_CASES_EMPTY",
                        "message": "测试集没有测试点",
                        "path": "test_suite_id",
                    }
                ]
            )
    errors = collect_publish_errors(version)
    if errors:
        _raise_publish(errors)

    settings = get_settings()
    profiles = (
        (
            await db.execute(
                select(LanguageProfile).where(
                    LanguageProfile.language_key.in_(version.allowed_languages or []),
                    LanguageProfile.enabled.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    disabled = sorted(
        set(version.allowed_languages or []) - {profile.language_key for profile in profiles}
    )
    if disabled:
        _raise_publish(
            [
                {
                    "code": "LANGUAGE_UNAVAILABLE",
                    "message": f"站点未启用 {', '.join(disabled)} 的评测环境，请改用已启用的语言。",
                    "path": "allowed_languages",
                }
            ]
        )
    if version.test_suite_id is not None and suite is not None:
        estimate = estimate_worst_case(
            version_limits=version.limits,
            language_defaults=[(p.language_key, p.defaults or {}) for p in profiles],
            case_count=suite.case_count,
            compile_wall_ms=settings.judge_compile_wall_ms,
            overhead_seconds=settings.judge_budget_overhead_seconds,
        )
        if estimate.total_seconds > settings.judge_total_budget_seconds:
            raise AppError(
                "BUDGET_EXCEEDED",
                f"评测预算超限：{estimate.case_count} 个测试点 × "
                f"{estimate.wall_ms / 1000:g} 秒 + 编译 {estimate.compile_seconds:g} 秒 + "
                f"余量 {estimate.overhead_seconds:g} 秒 = {estimate.total_seconds:g} 秒，"
                f"上限 {settings.judge_total_budget_seconds} 秒。请减少测试点或调整单点总耗时。",
                422,
                details={
                    **estimate.as_details(),
                    "budget_seconds": settings.judge_total_budget_seconds,
                },
            )

    problem = await db.get(Problem, version.problem_id)
    assert problem is not None  # problem_versions.problem_id 外键保证
    version.status = "published"
    version.published_at = _now()
    problem.published_version_id = version.id
    if problem.status == "draft":
        problem.status = "published"
    await audit.record(
        db,
        actor_id=actor_id,
        action="version.publish",
        object_type="problem_version",
        object_id=version.id,
        summary=f"发布题目 {problem.slug} 版本 v{version.version_no}",
        request_id=request_id,
    )
    await db.flush()
    return version


def _raise_publish(errors: list[dict[str, str]]) -> None:
    raise AppError("VALIDATION_ERROR", "发布前校验失败", 422, {"errors": errors})


async def archive_problem(
    db: AsyncSession,
    *,
    problem: Problem,
    actor_id: int | None,
    request_id: str | None,
) -> None:
    problem = await _lock_problem(db, problem.id)
    await _archive_problem_locked(db, problem=problem, actor_id=actor_id, request_id=request_id)


async def _archive_problem_locked(
    db: AsyncSession,
    *,
    problem: Problem,
    actor_id: int | None,
    request_id: str | None,
) -> None:
    if problem.status == "archived":
        return
    problem.status = "archived"
    await audit.record(
        db,
        actor_id=actor_id,
        action="problem.archive",
        object_type="problem",
        object_id=problem.id,
        summary=f"归档题目 {problem.slug}（历史版本与引用保留）",
        request_id=request_id,
    )
    await db.flush()


def _dump_samples(samples: list[SampleInput]) -> list[dict[str, Any]]:
    return [
        {
            "ordinal": idx + 1,
            "input": s.input,
            "output": s.output,
            "explanation": s.explanation,
        }
        for idx, s in enumerate(samples)
    ]


def load_samples(raw: list[dict[str, Any]]) -> list[Sample]:
    return [Sample.model_validate(item) for item in raw]


def _version_summary(version: ProblemVersion, current_id: int | None) -> AdminVersionSummary:
    return AdminVersionSummary(
        id=version.id,
        version_no=version.version_no,
        status=version.status,  # type: ignore[arg-type]
        published_at=version.published_at,
        test_suite_id=version.test_suite_id,
        change_note=version.change_note,
        is_current=version.id == current_id,
    )


def version_summary(version: ProblemVersion, current_id: int | None) -> AdminVersionSummary:
    return _version_summary(version, current_id)


def version_detail(version: ProblemVersion, current_id: int | None) -> AdminVersionDetail:
    return AdminVersionDetail(
        id=version.id,
        problem_id=version.problem_id,
        version_no=version.version_no,
        status=version.status,  # type: ignore[arg-type]
        statement_md=version.statement_md,
        input_spec_md=version.input_spec_md,
        output_spec_md=version.output_spec_md,
        hint_md=version.hint_md,
        samples=load_samples(version.samples),
        limits=Limits.model_validate(version.limits),
        checker=version.checker,  # type: ignore[arg-type]
        allowed_languages=list(version.allowed_languages),
        test_suite_id=version.test_suite_id,
        change_note=version.change_note,
        is_current=version.id == current_id,
        created_at=version.created_at,
        published_at=version.published_at,
    )


def problem_detail(
    problem: Problem,
    tags: list[Tag],
    versions: list[ProblemVersion],
    *,
    include_versions: bool,
) -> AdminProblemDetail:
    current_id = problem.published_version_id
    summaries = [_version_summary(v, current_id) for v in versions]
    published = next((s for s in summaries if s.is_current), None)
    draft = next((s for s in summaries if s.status == "draft"), None)
    return AdminProblemDetail(
        id=problem.id,
        slug=problem.slug,
        title=problem.title,
        difficulty=problem.difficulty,  # type: ignore[arg-type]
        visibility=problem.visibility,  # type: ignore[arg-type]
        status=problem.status,  # type: ignore[arg-type]
        tags=[TagDto(id=t.id, name=t.name) for t in tags],
        published_version=published,
        draft_version=draft,
        versions_count=len(versions),
        versions=summaries if include_versions else [],
        created_at=problem.created_at,
    )


__all__ = [
    "AVAILABLE_LANGUAGES",
    "Checker",
    "Difficulty",
    "Visibility",
    "archive_problem",
    "collect_publish_errors",
    "create_problem",
    "create_version",
    "load_samples",
    "patch_problem",
    "patch_version",
    "problem_detail",
    "publish_version",
    "resolve_tags",
    "tags_for_problems",
    "version_detail",
    "version_summary",
]
