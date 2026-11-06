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
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import ProblemVersion, TestSuite


def root_dir() -> Path:
    root = Path(get_settings().test_data_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def tmp_dir() -> Path:
    d = root_dir() / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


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
) -> dict[str, int]:
    """回收超宽限期的临时目录、无引用测试集行与无引用内容目录。

    引用校验：测试集行须被 ``problem_versions.test_suite_id`` 引用；
    内容目录须被（校验后仍存留的）``test_suites.storage_key`` 引用。
    有历史引用的测试集与版本一律保留。
    """
    settings = get_settings()
    grace = settings.orphan_grace_hours if grace_hours is None else grace_hours
    cutoff = time.time() - grace * 3600
    cutoff_dt = datetime.now(UTC) - timedelta(hours=grace)

    counts = {"tmp_removed": 0, "suites_removed": 0, "content_removed": 0}

    # 1) 超期临时目录（上传残余与解压暂存）
    for child in tmp_dir().iterdir():
        try:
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
    if stale_ids:
        counts["suites_removed"] = len(stale_ids)
        if not dry_run:
            await db.execute(delete(TestSuite).where(TestSuite.id.in_(stale_ids)))
            await db.commit()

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
