"""测试数据私有存储：路径防穿越、原子发布、Worker 只读接口与孤立内容回收。

目录布局（均位于 ``settings.test_data_dir`` 私有卷内，绝不进入任何静态服务）::

    <root>/tmp/upload_*.zip      上传临时文件（校验后即删）
    <root>/tmp/extract_*/        解压暂存（原子发布后消失）
    <root>/content/<sha256>/     不可变内容目录（manifest.json + tests/...）
"""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.core.config import get_settings
from app.core.db import engine
from app.core.errors import AppError
from app.models import ProblemVersion, TestSuite

#: 同一异步任务内的可重入深度（嵌套调用共享一把锁，避免同进程自锁）
_lock_depth: ContextVar[int] = ContextVar("storage_write_lock_depth", default=0)


def root_dir() -> Path:
    root = Path(get_settings().test_data_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def tmp_dir() -> Path:
    d = root_dir() / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


@asynccontextmanager
async def storage_write_lock(namespace: str | None = None):
    """跨进程存储写锁（PostgreSQL 会话级 advisory lock）。

    覆盖内容落位、数据库引用建立/提交与文件删除决定。锁在专用连接上持有：
    业务事务提交后仍保持，直到文件清理完成；异常路径显式解锁并归还连接。
    同一异步任务内可重入（嵌套调用不重复加锁，避免同进程自锁）。

    锁顺序约定：存储写锁 -> Problem 行 -> ProblemVersion 行 -> TestSuite 行。
    """
    depth = _lock_depth.get()
    if depth:
        token = _lock_depth.set(depth + 1)
        try:
            yield
        finally:
            _lock_depth.reset(token)
        return

    key = namespace or get_settings().storage_lock_namespace
    async with engine.connect() as conn:
        await conn.execute(text("SELECT pg_advisory_lock(hashtext(:key))"), {"key": key})
        token = _lock_depth.set(1)
        try:
            yield
        finally:
            try:
                await conn.execute(text("SELECT pg_advisory_unlock(hashtext(:key))"), {"key": key})
            except Exception:
                # 连接已断开时锁随会话结束自动释放；不覆盖原始异常
                pass
            finally:
                _lock_depth.reset(token)


async def _lease_key(path: Path) -> str:
    """临时租约的稳定键：解析后的绝对路径（跨进程/跨 API-CLI 一致）。"""
    return str(path.resolve())


@asynccontextmanager
async def tmp_lease(*paths: Path):
    """跨进程活动临时租约（PostgreSQL 会话级 advisory lock，按路径加锁）。

    上传/CLI 在写入临时文件前持有租约；GC 用 ``pg_try_advisory_lock`` 核验，
    只要任一进程仍持锁即跳过该条目。持锁进程正常结束或异常退出时，会话结束
    自动释放，后续 GC 按回收规则清理。多路径在同一连接上加锁以减少连接占用。
    """
    keys = sorted({await _lease_key(p) for p in paths})
    if not keys:
        yield
        return
    async with engine.connect() as conn:
        for key in keys:
            await conn.execute(
                text("SELECT pg_advisory_lock(hashtextextended(:key, 0))"), {"key": key}
            )
        try:
            yield
        finally:
            for key in keys:
                try:
                    await conn.execute(
                        text("SELECT pg_advisory_unlock(hashtextextended(:key, 0))"),
                        {"key": key},
                    )
                except Exception:
                    # 连接断开时锁随会话自动释放，不覆盖原始异常
                    pass


async def tmp_is_active(conn: AsyncConnection, path: Path) -> bool:
    """核验临时条目是否被任一进程持有租约（try-lock 成功即无活动使用方）。"""
    key = await _lease_key(path)
    acquired = (
        await conn.execute(
            text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))"), {"key": key}
        )
    ).scalar_one()
    if not acquired:
        return True
    await conn.execute(text("SELECT pg_advisory_unlock(hashtextextended(:key, 0))"), {"key": key})
    return False


def _resolve_within(root: Path, relative: str) -> Path:
    """解析相对路径并保证位于 root 之内（拒绝越界）。"""
    candidate = (root / relative).resolve()
    if candidate != root and root not in candidate.parents:
        raise AppError("NOT_FOUND", "资源不存在", 404)
    return candidate


def content_dir(storage_key: str) -> Path:
    return _resolve_within(root_dir(), storage_key)


def atomic_publish(extract_dir: Path, content_hash: str) -> str:
    """把校验后的解压目录原子落位为不可变内容目录，返回 storage_key。

    相同内容指纹已存在时复用既有目录（去重），删除本次暂存。
    """
    root = root_dir()
    digest = content_hash.removeprefix("sha256:")
    storage_key = f"content/{digest}"
    target = root / storage_key
    if target.exists():
        if not (target / "manifest.json").is_file():
            # 复用前核验完整性：不完整目录在锁内清除后重新落位
            shutil.rmtree(target, ignore_errors=True)
        else:
            shutil.rmtree(extract_dir, ignore_errors=True)
            return storage_key
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(extract_dir, target)
    except OSError:
        # 并发上传相同内容：目标已存在则复用
        if target.exists():
            shutil.rmtree(extract_dir, ignore_errors=True)
            return storage_key
        # 跨设备（临时目录与私有卷不在同一磁盘）时先复制到同盘暂存再原子改名
        staging = target.parent / f".staging-{uuid4().hex}"
        try:
            shutil.move(str(extract_dir), str(staging))
            try:
                os.replace(staging, target)
            except OSError:
                shutil.rmtree(staging, ignore_errors=True)
                if target.exists():
                    return storage_key
                raise
        except OSError:
            shutil.rmtree(staging, ignore_errors=True)
            raise
    return storage_key


def read_test_file(storage_key: str, rel_path: str) -> bytes:
    """Worker 只读访问接口：按 storage_key + 包内相对路径读取，禁止越界与超限。"""
    base = _resolve_within(root_dir(), storage_key)
    target = _resolve_within(base, rel_path)
    if not target.is_file():
        raise AppError("NOT_FOUND", "资源不存在", 404)
    limit = get_settings().upload_file_max_bytes
    chunks: list[bytes] = []
    total = 0
    with target.open("rb") as fh:
        while chunk := fh.read(65536):
            total += len(chunk)
            if total > limit:
                raise AppError("UPLOAD_TOO_LARGE", "文件超出单文件上限", 413)
            chunks.append(chunk)
    return b"".join(chunks)


async def gc_test_data(
    db: AsyncSession,
    *,
    grace_hours: int | None = None,
    dry_run: bool = False,
    _snapshot_hook: Callable[[], Awaitable[None]] | None = None,
) -> dict[str, int]:
    """在存储写锁内回收超期临时目录、无引用测试集行与无引用内容目录。

    锁覆盖「读取候选 -> 删除行并提交 -> 重新读取引用 -> 删除内容目录」全过程，
    与上传/绑定/克隆/发布互斥，避免 GC 删除刚被复用的内容。
    引用校验：测试集行须被 ``problem_versions.test_suite_id`` 引用；
    内容目录须被（提交后仍存留的）``test_suites.storage_key`` 引用。

    ``_snapshot_hook`` 仅供并发回归测试在「候选快照后、删除前」插入同步点。
    """
    async with storage_write_lock():
        return await _gc_locked(
            db, grace_hours=grace_hours, dry_run=dry_run, snapshot_hook=_snapshot_hook
        )


async def _gc_locked(
    db: AsyncSession,
    *,
    grace_hours: int | None,
    dry_run: bool,
    snapshot_hook: Callable[[], Awaitable[None]] | None,
) -> dict[str, int]:
    settings = get_settings()
    grace = settings.orphan_grace_hours if grace_hours is None else grace_hours
    cutoff = time.time() - grace * 3600
    cutoff_dt = datetime.now(UTC) - timedelta(hours=grace)

    counts = {"tmp_removed": 0, "suites_removed": 0, "content_removed": 0, "commit_failed": 0}

    # 1) 超期临时文件/目录（跨进程租约核验：任一进程仍在写入则跳过）
    async with engine.connect() as probe:
        for child in tmp_dir().iterdir():
            try:
                if await tmp_is_active(probe, child):
                    continue
                if child.stat().st_mtime >= cutoff:
                    continue
                counts["tmp_removed"] += 1
                if not dry_run:
                    if child.is_dir():
                        shutil.rmtree(child, ignore_errors=True)
                    else:
                        child.unlink(missing_ok=True)
            except OSError:
                continue

    # 2) 超期且无版本引用的测试集行（先删行，再据此判断内容目录引用）
    stmt = (
        select(TestSuite.id)
        .outerjoin(ProblemVersion, ProblemVersion.test_suite_id == TestSuite.id)
        .where(TestSuite.created_at < cutoff_dt, ProblemVersion.id.is_(None))
    )
    stale_ids = list((await db.execute(stmt)).scalars())
    if snapshot_hook is not None:
        await snapshot_hook()
    if stale_ids:
        counts["suites_removed"] = len(stale_ids)
        if not dry_run:
            try:
                await db.execute(delete(TestSuite).where(TestSuite.id.in_(stale_ids)))
                await db.commit()
            except Exception:
                # DB 删除失败：保留文件，交由下一次 GC 依据数据库事实恢复
                await db.rollback()
                counts["suites_removed"] = 0
                counts["commit_failed"] = 1
                return counts

    # 3) 无引用内容目录（dry-run 下待删测试集行仍存在，需显式排除）
    stmt_ref = select(TestSuite.storage_key)
    if dry_run and stale_ids:
        stmt_ref = stmt_ref.where(TestSuite.id.not_in(stale_ids))
    referenced = set((await db.execute(stmt_ref)).scalars())
    content_root = root_dir() / "content"
    if content_root.is_dir():
        for child in content_root.iterdir():
            key = f"content/{child.name}"
            try:
                if key in referenced or child.stat().st_mtime >= cutoff:
                    continue
                counts["content_removed"] += 1
                if not dry_run:
                    shutil.rmtree(child, ignore_errors=True)
            except OSError:
                continue

    return counts
