"""管理端题库接口（API_CONTRACT §10.1/§10.2）。

路由挂载时统一注入 ``admin_write_guard``：非管理员一律 404，写操作强制 CSRF 与 Origin。
"""

from __future__ import annotations

import shutil
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import uuid4
from zlib import error as ZlibError

from fastapi import APIRouter, File, Query, Request, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, or_, select

from app import storage
from app.api.deps import AdminUser, DbSession
from app.core.errors import AppError
from app.models import Problem, ProblemVersion, TestCase, TestSuite
from app.schemas.common import Page, parse_positive_big_id
from app.schemas.problem import (
    AdminProblemDetail,
    AdminVersionDetail,
    CreateProblemRequest,
    CreateVersionRequest,
    ProblemBatchUpdateRequest,
    ProblemBatchUpdateResponse,
    ProblemBatchUpdateResult,
    ProblemImportResponse,
    ProblemPackageConfig,
    ProblemStatus,
    PublishProblemBatchRequest,
    PublishProblemBatchResponse,
    PublishProblemEditRequest,
    PublishProblemEditResponse,
    PublishProblemError,
    PublishProblemResult,
    TestSuiteUploadResponse,
    UpdateProblemRequest,
    UpdateVersionRequest,
    ValidationReport,
    VersionListResponse,
    Visibility,
)
from app.services import attachments, audit, featured_lists, rankings
from app.services.problem_service import (
    archive_problem,
    create_problem,
    create_version,
    patch_problem,
    patch_version,
    problem_detail,
    publish_first_version,
    publish_problem_edit,
    publish_version,
    tags_for_problems,
    update_problem_state,
    version_detail,
    version_summary,
)
from app.services.test_package import PackageError, PackageLimits, validate_package

router = APIRouter(prefix="/admin", tags=["admin-problems"])

_UPLOAD_CHUNK = 65536


@asynccontextmanager
async def _validated_upload(
    file: UploadFile, *, import_problem: bool = False
) -> AsyncIterator[dict[str, Any]]:
    limits = PackageLimits.from_settings()
    zip_path = storage.tmp_dir() / f"upload_{uuid4().hex}.zip"
    extract_dir = storage.tmp_dir() / f"extract_{uuid4().hex}"
    async with storage.tmp_lease(zip_path, extract_dir):
        try:
            written = 0
            try:
                with zip_path.open("wb") as fh:
                    while chunk := await file.read(_UPLOAD_CHUNK):
                        written += len(chunk)
                        if written > limits.zip_max_bytes:
                            raise PackageError(
                                "UPLOAD_TOO_LARGE",
                                "数据包体积超出限制",
                                413,
                                [
                                    {
                                        "code": "UPLOAD_TOO_LARGE",
                                        "path": "ZIP",
                                        "message": (
                                            f"压缩包为 {file.size or written} 字节，"
                                            f"上限为 {limits.zip_max_bytes} 字节。"
                                        ),
                                    }
                                ],
                            )
                        fh.write(chunk)
            finally:
                await file.close()
            try:
                outcome = await run_in_threadpool(
                    validate_package, zip_path, extract_dir, limits, import_problem=import_problem
                )
            except (zipfile.BadZipFile, EOFError, RuntimeError, ZlibError) as exc:
                raise AppError(
                    "TEST_SUITE_INVALID",
                    "ZIP 数据损坏、加密或压缩方式不受支持",
                    422,
                    {
                        "errors": [
                            {
                                "code": "SCHEMA_VIOLATION",
                                "path": "ZIP",
                                "message": "无法读取压缩包内容，请使用未加密的 ZIP 格式重新压缩。",
                            }
                        ]
                    },
                ) from exc
            yield outcome
        except PackageError as exc:
            raise AppError(
                exc.top_code, exc.message, exc.status_code, {"errors": exc.errors}
            ) from exc
        finally:
            zip_path.unlink(missing_ok=True)
            shutil.rmtree(extract_dir, ignore_errors=True)


def _import_diagnostics(exc: AppError) -> AppError:
    if exc.status_code != 422 or not isinstance(exc.details, dict):
        return exc
    details = dict(exc.details)
    errors = details.get("errors") or [
        {"code": exc.code, "message": item["message"], "path": item["field"]}
        for item in details.get("fields", [])
    ]
    if exc.code == "BUDGET_EXCEEDED":
        run_budget_ms = int(details["budget_seconds"] * 1000) - round(
            (details["compile_seconds"] + details["overhead_seconds"]) * 1000
        )
        wall_ms = run_budget_ms // details["case_count"]
        case_count = run_budget_ms // details["wall_ms"]
        if wall_ms >= 100:
            errors.append(
                {
                    "code": exc.code,
                    "path": "limits.wall_ms",
                    "message": (
                        f"保留 {details['case_count']} 个测试点时，单点总耗时最多 {wall_ms} ms。"
                    ),
                }
            )
        if case_count >= 1:
            errors.append(
                {
                    "code": exc.code,
                    "path": "tests/",
                    "message": (
                        f"或保留 {details['wall_ms']} ms 的单点总耗时，"
                        f"将测试点减至 {case_count} 个以内。"
                    ),
                }
            )
    if errors:
        details["errors"] = []
        for issue in errors:
            path = issue.get("path", "")
            if path == "statement_md":
                path = "statement.md"
            elif path.split(".", 1)[0] in ProblemPackageConfig.model_fields:
                path = f"problem.json.{path}"
            details["errors"].append({**issue, **({"path": path} if path else {})})
    return AppError(exc.code, exc.message, exc.status_code, details, exc.headers)


@asynccontextmanager
async def _import_transaction(db: DbSession) -> AsyncIterator[None]:
    async with storage.storage_write_lock():
        try:
            yield
        except AppError as exc:
            await db.rollback()
            translated = _import_diagnostics(exc)
            if translated is exc:
                raise
            raise translated from exc


async def _store_suite(db: DbSession, outcome: dict[str, Any], actor_id: int) -> TestSuite:
    storage_key = storage.atomic_publish(outcome["extract_dir"], outcome["content_hash"])
    report = outcome["report"]
    suite = TestSuite(
        content_hash=outcome["content_hash"],
        storage_key=storage_key,
        manifest=outcome["manifest"],
        case_count=report["case_count"],
        file_count=report["file_count"],
        total_bytes=report["total_bytes"],
        created_by=actor_id,
    )
    db.add(suite)
    await db.flush()
    db.add_all(TestCase(test_suite_id=suite.id, **row) for row in outcome["cases"])
    return suite


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _parse_id(raw: str) -> int:
    try:
        return parse_positive_big_id(raw)
    except ValueError as exc:
        raise AppError("NOT_FOUND", "资源不存在", 404) from exc


async def _get_problem(db: DbSession, raw: str) -> Problem:
    problem = await db.get(Problem, _parse_id(raw))
    if problem is None:
        raise AppError("NOT_FOUND", "题目不存在", 404)
    return problem


async def _get_version(db: DbSession, raw: str) -> ProblemVersion:
    version = await db.get(ProblemVersion, _parse_id(raw))
    if version is None:
        raise AppError("NOT_FOUND", "版本不存在", 404)
    return version


async def _problem_versions(db: DbSession, problem_id: int) -> list[ProblemVersion]:
    rows = await db.execute(
        select(ProblemVersion)
        .where(ProblemVersion.problem_id == problem_id)
        .order_by(ProblemVersion.version_no)
    )
    return list(rows.scalars())


async def _admin_detail(
    db: DbSession, problem: Problem, *, include_versions: bool
) -> AdminProblemDetail:
    tag_map = await tags_for_problems(db, [problem.id])
    versions = await _problem_versions(db, problem.id)
    detail = problem_detail(
        problem, tag_map.get(problem.id, []), versions, include_versions=include_versions
    )
    detail.featured_list_ids = await featured_lists.featured_ids(db, problem.id)
    return detail


async def _admin_version_detail(
    db: DbSession, version: ProblemVersion, current_id: int | None
) -> AdminVersionDetail:
    detail = version_detail(version, current_id)
    detail.attachments = await attachments.list_attachments(db, version.id)
    return detail


@router.get("/problems", response_model=Page[AdminProblemDetail])
async def admin_list_problems(
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status_: Annotated[ProblemStatus | None, Query(alias="status")] = None,
    visibility: Annotated[Visibility | None, Query()] = None,
    include_archived: bool = True,
) -> Page[AdminProblemDetail]:
    stmt = select(Problem)
    if q:
        pattern = f"%{_escape_like(q)}%"
        stmt = stmt.where(
            or_(Problem.title.ilike(pattern, escape="\\"), Problem.slug.ilike(pattern, escape="\\"))
        )
    if status_ is not None:
        stmt = stmt.where(Problem.status == status_)
    elif not include_archived:
        stmt = stmt.where(Problem.status != "archived")
    if visibility is not None:
        stmt = stmt.where(Problem.visibility == visibility)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        (
            await db.execute(
                stmt.order_by(Problem.id).offset((page - 1) * page_size).limit(page_size)
            )
        )
        .scalars()
        .all()
    )

    tag_map = await tags_for_problems(db, [p.id for p in rows])
    items = []
    for problem in rows:
        versions = await _problem_versions(db, problem.id)
        items.append(
            problem_detail(problem, tag_map.get(problem.id, []), versions, include_versions=False)
        )
    return Page(items=items, total=total, page=page, page_size=page_size)


@router.post("/problems", response_model=AdminProblemDetail, status_code=status.HTTP_201_CREATED)
async def admin_create_problem(
    request: Request, body: CreateProblemRequest, db: DbSession, user: AdminUser
) -> AdminProblemDetail:
    problem = await create_problem(
        db, body=body, actor_id=user.id, request_id=getattr(request.state, "request_id", None)
    )
    await db.commit()
    return await _admin_detail(db, problem, include_versions=True)


@router.post(
    "/problems/import",
    response_model=ProblemImportResponse,
    status_code=status.HTTP_201_CREATED,
)
async def admin_import_problem(
    request: Request, db: DbSession, user: AdminUser, file: Annotated[UploadFile, File()]
) -> ProblemImportResponse:
    request_id = getattr(request.state, "request_id", None)
    async with _validated_upload(file, import_problem=True) as outcome:
        config: ProblemPackageConfig = outcome["problem_config"]
        async with _import_transaction(db):
            problem = await create_problem(
                db, body=config, actor_id=user.id, request_id=request_id, advance_slug=True
            )
            [version] = await _problem_versions(db, problem.id)
            if config.featured_list_ids:
                await featured_lists.set_featured_lists(db, problem.id, config.featured_list_ids)
            if outcome["attachments"]:
                await attachments.change_attachments(db, version.id, outcome["attachments"])
            suite = await _store_suite(db, outcome, user.id)
            await patch_version(
                db,
                version=version,
                body=UpdateVersionRequest(
                    statement_md=outcome["statement_md"],
                    input_spec_md=config.input_spec_md,
                    output_spec_md=config.output_spec_md,
                    hint_md=config.hint_md,
                    samples=config.samples,
                    limits=config.limits,
                    checker=config.checker,
                    allowed_languages=list(config.allowed_languages),
                    test_suite_id=suite.id,
                ),
                actor_id=user.id,
                request_id=request_id,
            )
            await publish_first_version(
                db,
                problem_id=problem.id,
                version_id=version.id,
                visibility=None,
                actor_id=user.id,
                request_id=request_id,
            )
            await audit.record(
                db,
                actor_id=user.id,
                action="problem.import",
                object_type="problem",
                object_id=problem.id,
                summary=f"导入并发布题目 {problem.slug}（{suite.case_count} 个测试点）",
                request_id=request_id,
            )
            await db.commit()
        if problem.visibility == "public":
            await rankings.invalidate_practice_cache()
        return ProblemImportResponse(
            problem=await _admin_detail(db, problem, include_versions=True),
            report=ValidationReport.model_validate(outcome["report"]),
        )


@router.post("/problems/publish-batch", response_model=PublishProblemBatchResponse)
async def admin_publish_problem_batch(
    request: Request, body: PublishProblemBatchRequest, db: DbSession, user: AdminUser
) -> PublishProblemBatchResponse:
    actor_id = user.id
    request_id = getattr(request.state, "request_id", None)
    visibility = None if body.visibility == "keep" else body.visibility
    results = []
    published = False
    try:
        for item in body.items:
            error = None
            async with storage.storage_write_lock():
                try:
                    await publish_first_version(
                        db,
                        problem_id=item.problem_id,
                        version_id=item.version_id,
                        visibility=visibility,
                        actor_id=actor_id,
                        request_id=request_id,
                    )
                    await db.commit()
                    published = True
                except AppError as exc:
                    await db.rollback()
                    if exc.status_code not in (404, 409, 422):
                        raise
                    error = PublishProblemError(
                        code=exc.code, message=exc.message, details=exc.details
                    )
            results.append(
                PublishProblemResult(
                    problem_id=item.problem_id, version_id=item.version_id, error=error
                )
            )
    finally:
        if published:
            await rankings.invalidate_practice_cache()
    return PublishProblemBatchResponse(items=results)


@router.post("/problems/update-batch", response_model=ProblemBatchUpdateResponse)
async def admin_update_problem_batch(
    request: Request, body: ProblemBatchUpdateRequest, db: DbSession, user: AdminUser
) -> ProblemBatchUpdateResponse:
    actor_id = user.id
    request_id = getattr(request.state, "request_id", None)
    results = []
    updated = False
    try:
        for problem_id in body.problem_ids:
            error = None
            try:
                await update_problem_state(
                    db,
                    problem_id=problem_id,
                    action=body.action,
                    actor_id=actor_id,
                    request_id=request_id,
                )
                await db.commit()
                updated = True
            except AppError as exc:
                await db.rollback()
                if exc.status_code not in (404, 409):
                    raise
                error = PublishProblemError(code=exc.code, message=exc.message, details=exc.details)
            results.append(ProblemBatchUpdateResult(problem_id=problem_id, error=error))
    finally:
        if updated:
            await rankings.invalidate_practice_cache()
    return ProblemBatchUpdateResponse(items=results)


@router.get("/problems/{problem_id}", response_model=AdminProblemDetail)
async def admin_get_problem(problem_id: str, db: DbSession) -> AdminProblemDetail:
    problem = await _get_problem(db, problem_id)
    return await _admin_detail(db, problem, include_versions=True)


@router.patch("/problems/{problem_id}", response_model=AdminProblemDetail)
async def admin_patch_problem(
    request: Request,
    problem_id: str,
    body: UpdateProblemRequest,
    db: DbSession,
    user: AdminUser,
) -> AdminProblemDetail:
    problem = await _get_problem(db, problem_id)
    await patch_problem(
        db,
        problem=problem,
        body=body,
        actor_id=user.id,
        request_id=getattr(request.state, "request_id", None),
    )
    await db.commit()
    await rankings.invalidate_practice_cache()
    return await _admin_detail(db, problem, include_versions=True)


@router.post("/problems/{problem_id}/publish", response_model=PublishProblemEditResponse)
async def admin_publish_problem_edit(
    request: Request,
    problem_id: str,
    body: PublishProblemEditRequest,
    db: DbSession,
    user: AdminUser,
) -> PublishProblemEditResponse:
    async with storage.storage_write_lock():
        problem, version = await publish_problem_edit(
            db,
            problem_id=_parse_id(problem_id),
            body=body,
            actor_id=user.id,
            request_id=getattr(request.state, "request_id", None),
        )
        response = PublishProblemEditResponse(
            problem=await _admin_detail(db, problem, include_versions=True),
            version=await _admin_version_detail(db, version, version.id),
        )
        await db.commit()
    await rankings.invalidate_practice_cache()
    return response


@router.delete("/problems/{problem_id}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_archive_problem(
    request: Request, problem_id: str, db: DbSession, user: AdminUser
) -> Response:
    problem = await _get_problem(db, problem_id)
    await archive_problem(
        db,
        problem=problem,
        actor_id=user.id,
        request_id=getattr(request.state, "request_id", None),
    )
    await db.commit()
    await rankings.invalidate_practice_cache()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/problems/{problem_id}/versions",
    response_model=AdminVersionDetail,
    status_code=status.HTTP_201_CREATED,
)
async def admin_create_version(
    request: Request,
    problem_id: str,
    body: CreateVersionRequest,
    db: DbSession,
    user: AdminUser,
) -> AdminVersionDetail:
    problem = await _get_problem(db, problem_id)
    async with storage.storage_write_lock():
        version = await create_version(
            db,
            problem=problem,
            body=body,
            actor_id=user.id,
            request_id=getattr(request.state, "request_id", None),
        )
        await db.commit()
    return await _admin_version_detail(db, version, problem.published_version_id)


@router.get("/problems/{problem_id}/versions", response_model=VersionListResponse)
async def admin_list_versions(problem_id: str, db: DbSession) -> VersionListResponse:
    problem = await _get_problem(db, problem_id)
    versions = await _problem_versions(db, problem.id)
    current = problem.published_version_id
    return VersionListResponse(items=[version_summary(v, current) for v in versions])


@router.get("/versions/{version_id}", response_model=AdminVersionDetail)
async def admin_get_version(version_id: str, db: DbSession) -> AdminVersionDetail:
    version = await _get_version(db, version_id)
    problem = await db.get(Problem, version.problem_id)
    assert problem is not None
    return await _admin_version_detail(db, version, problem.published_version_id)


@router.get("/versions/{version_id}/attachments/{filename}", response_class=Response)
async def admin_get_attachment(version_id: str, filename: str, db: DbSession) -> Response:
    version = await _get_version(db, version_id)
    return await attachments.attachment_response(db, version.id, filename)


@router.patch("/versions/{version_id}", response_model=AdminVersionDetail)
async def admin_patch_version(
    request: Request,
    version_id: str,
    body: UpdateVersionRequest,
    db: DbSession,
    user: AdminUser,
) -> AdminVersionDetail:
    version = await _get_version(db, version_id)
    async with storage.storage_write_lock():
        await patch_version(
            db,
            version=version,
            body=body,
            actor_id=user.id,
            request_id=getattr(request.state, "request_id", None),
        )
        await db.commit()
    problem = await db.get(Problem, version.problem_id)
    assert problem is not None
    return await _admin_version_detail(db, version, problem.published_version_id)


@router.post("/versions/{version_id}/publish", response_model=AdminVersionDetail)
async def admin_publish_version(
    request: Request, version_id: str, db: DbSession, user: AdminUser
) -> AdminVersionDetail:
    version = await _get_version(db, version_id)
    async with storage.storage_write_lock():
        await publish_version(
            db,
            version=version,
            actor_id=user.id,
            request_id=getattr(request.state, "request_id", None),
        )
        await db.commit()
    await rankings.invalidate_practice_cache()
    problem = await db.get(Problem, version.problem_id)
    assert problem is not None
    return await _admin_version_detail(db, version, problem.published_version_id)


@router.post(
    "/problems/{problem_id}/test-suites",
    response_model=TestSuiteUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def admin_upload_test_suite(
    request: Request,
    problem_id: str,
    db: DbSession,
    user: AdminUser,
    file: Annotated[UploadFile, File()],
) -> TestSuiteUploadResponse:
    problem = await _get_problem(db, problem_id)
    async with _validated_upload(file) as outcome:
        async with storage.storage_write_lock():
            suite = await _store_suite(db, outcome, user.id)
            await audit.record(
                db,
                actor_id=user.id,
                action="test_suite.upload",
                object_type="test_suite",
                object_id=suite.id,
                summary=(
                    f"题目 {problem.slug} 上传数据包：{suite.case_count} 测试点 / "
                    f"{suite.file_count} 文件 / {suite.total_bytes} 字节"
                ),
                request_id=getattr(request.state, "request_id", None),
            )
            # DB 失败时 content 目录已落位：由宽限期 GC 回收（§6.1 孤立文件）
            await db.commit()
        return TestSuiteUploadResponse(
            test_suite_id=suite.id,
            report=ValidationReport.model_validate(outcome["report"]),
        )


@router.get("/test-suites/{suite_id}", response_model=ValidationReport)
async def admin_get_test_suite(suite_id: str, db: DbSession) -> ValidationReport:
    suite = await db.get(TestSuite, _parse_id(suite_id))
    if suite is None:
        raise AppError("NOT_FOUND", "测试集不存在", 404)
    return ValidationReport(
        ok=True,
        case_count=suite.case_count,
        file_count=suite.file_count,
        total_bytes=suite.total_bytes,
        content_hash=suite.content_hash,
        manifest={"format_version": suite.manifest.get("format_version", 1)},
        errors=[],
        warnings=[],
    )


__all__ = ["router"]
