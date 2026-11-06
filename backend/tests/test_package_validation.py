"""测试数据包校验（§13.4 全部错误码）、存储原子发布/只读访问与宽限期 GC。"""

from __future__ import annotations

import hashlib
import io
import json
import os
import time
import warnings
import zipfile
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.core.db import session_scope
from app.core.errors import AppError
from app.models.problem import Problem, ProblemVersion
from app.models.problem import TestSuite as SuiteModel
from app.services.test_package import PackageError, PackageLimits, validate_package

BASE_MANIFEST = {
    "format_version": 1,
    "name": "A+B demo",
    "cases": [
        {"id": "001", "input": "tests/001.in", "answer": "tests/001.out"},
        {"id": "002", "input": "tests/002.in", "answer": "tests/002.out"},
    ],
}
BASE_FILES = {
    "tests/001.in": b"1 2\n",
    "tests/001.out": b"3\n",
    "tests/002.in": b"-5 7\n",
    "tests/002.out": b"2\n",
}


def build_zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, payload in entries.items():
            zf.writestr(name, payload)
    return buf.getvalue()


def package(manifest: dict | None = None, files: dict[str, bytes | None] | None = None) -> bytes:
    """组装 ZIP；``files`` 中值为 ``None`` 表示从默认文件集中移除该条目。"""
    m = BASE_MANIFEST if manifest is None else manifest
    entries: dict[str, bytes] = {"manifest.json": json.dumps(m).encode()}
    entries.update(BASE_FILES)
    for name, payload in (files or {}).items():
        if payload is None:
            entries.pop(name, None)
        else:
            entries[name] = payload
    return build_zip(entries)


def write_pkg(tmp_path: Path, payload: bytes) -> Path:
    path = tmp_path / "pkg.zip"
    path.write_bytes(payload)
    return path


def expect_error(
    tmp_path: Path,
    payload: bytes,
    code: str,
    *,
    top: str = "TEST_SUITE_INVALID",
    status: int = 422,
    limits: PackageLimits | None = None,
) -> PackageError:
    with pytest.raises(PackageError) as excinfo:
        validate_package(write_pkg(tmp_path, payload), tmp_path / "extract", limits)
    err = excinfo.value
    assert err.top_code == top, err.errors
    assert err.status_code == status, err.errors
    assert any(e["code"] == code for e in err.errors), err.errors
    return err


# ---------- 合法包 ----------


async def test_valid_flat_package(tmp_path: Path):
    outcome = validate_package(write_pkg(tmp_path, package()), tmp_path / "extract")
    report = outcome["report"]
    assert report["ok"] is True
    assert report["case_count"] == 2
    assert report["file_count"] == 4
    assert report["total_bytes"] == sum(len(v) for v in BASE_FILES.values()) + len(
        json.dumps(BASE_MANIFEST).encode()
    )
    assert report["errors"] == []
    assert report["warnings"] == []
    assert outcome["content_hash"].startswith("sha256:")
    rows = outcome["cases"]
    assert [r["ordinal"] for r in rows] == [1, 2]
    assert [r["case_key"] for r in rows] == ["001", "002"]
    assert rows[0]["input_key"] == "tests/001.in"
    assert len(rows[0]["input_sha256"]) == 64
    # R5：TestCase 记录的大小/SHA256 与实际落盘文件逐项一致
    for row in rows:
        for key in ("input", "answer"):
            path = tmp_path / "extract" / row[f"{key}_key"]
            assert path.stat().st_size == row[f"{key}_bytes"]
            assert hashlib.sha256(path.read_bytes()).hexdigest() == row[f"{key}_sha256"]
    assert (tmp_path / "extract" / "tests" / "001.in").read_bytes() == b"1 2\n"
    # 同内容再次校验得到相同指纹（原子发布去重依据）
    again = validate_package(write_pkg(tmp_path, package()), tmp_path / "extract2")
    assert again["content_hash"] == outcome["content_hash"]


async def test_valid_subdir_package(tmp_path: Path):
    manifest = {
        "format_version": 1,
        "cases": [
            {"id": "10", "input": "tests/basic/10.in", "answer": "tests/basic/10.out"},
            {"id": "11", "input": "tests/edge/11.in", "answer": "tests/edge/11.out"},
            {"id": "12", "input": "tests/big/12.in", "answer": "tests/big/12.out"},
        ],
    }
    files = {
        "tests/basic/10.in": b"a\n",
        "tests/basic/10.out": b"b\n",
        "tests/edge/11.in": b"c\n",
        "tests/edge/11.out": b"d\n",
        "tests/big/12.in": b"e\n",
        "tests/big/12.out": b"f\n",
    }
    outcome = validate_package(write_pkg(tmp_path, package(manifest, files)), tmp_path / "ex")
    assert outcome["report"]["case_count"] == 3
    assert outcome["cases"][0]["input_key"] == "tests/basic/10.in"


async def test_unreferenced_file_warning(tmp_path: Path):
    outcome = validate_package(
        write_pkg(tmp_path, package(files={"tests/extra.txt": b"ignore"})), tmp_path / "ex"
    )
    warnings = outcome["report"]["warnings"]
    assert len(warnings) == 1
    assert warnings[0]["code"] == "UNREFERENCED_FILE"
    assert warnings[0]["path"] == "tests/extra.txt"
    assert outcome["report"]["file_count"] == 4  # 未引用文件不入测试集


# ---------- §13.4 非法样例 ----------


async def test_format_version_unsupported(tmp_path: Path):
    # #1 format_version: 2
    m = {**BASE_MANIFEST, "format_version": 2}
    expect_error(tmp_path, package(m), "FORMAT_UNSUPPORTED")


@pytest.mark.parametrize(
    "manifest,code",
    [
        ({**BASE_MANIFEST, "cases": []}, "CASE_COUNT_ZERO"),  # #2 下半
        ({k: v for k, v in BASE_MANIFEST.items() if k != "cases"}, "SCHEMA_VIOLATION"),  # #2 上半
        ({**BASE_MANIFEST, "cases": "001"}, "SCHEMA_VIOLATION"),
        ({**BASE_MANIFEST, "format_version": "1"}, "SCHEMA_VIOLATION"),
        ({k: v for k, v in BASE_MANIFEST.items() if k != "format_version"}, "SCHEMA_VIOLATION"),
        ({**BASE_MANIFEST, "extra": 1}, "SCHEMA_VIOLATION"),  # additionalProperties
    ],
)
async def test_manifest_structure_errors(tmp_path: Path, manifest, code):
    expect_error(tmp_path, package(manifest), code)


async def test_bad_json_and_missing_manifest(tmp_path: Path):
    expect_error(tmp_path, build_zip({"manifest.json": b"{not json"}), "SCHEMA_VIOLATION")
    # 非对象 manifest
    expect_error(tmp_path, build_zip({"manifest.json": b"[]"}), "SCHEMA_VIOLATION")
    # manifest 不在根（#14）
    entries = {"pkg/manifest.json": json.dumps(BASE_MANIFEST).encode(), **BASE_FILES}
    expect_error(tmp_path, build_zip(entries), "MANIFEST_NOT_FOUND")
    entries2 = {k: v for k, v in BASE_FILES.items()}
    expect_error(tmp_path, build_zip(entries2), "MANIFEST_NOT_FOUND")


async def test_duplicate_case_id(tmp_path: Path):
    # #3 两个 case 同一 id
    m = {
        **BASE_MANIFEST,
        "cases": [
            {"id": "001", "input": "tests/001.in", "answer": "tests/001.out"},
            {"id": "001", "input": "tests/002.in", "answer": "tests/002.out"},
        ],
    }
    expect_error(tmp_path, package(m), "DUPLICATE_CASE_ID")


@pytest.mark.parametrize(
    "cases,code",
    [
        ([{"id": "001", "answer": "tests/001.out"}], "SCHEMA_VIOLATION"),  # 缺 input
        ([{"id": "001", "input": "tests/001.in"}], "SCHEMA_VIOLATION"),  # 缺 answer
        ([{"id": "001", "input": 1, "answer": "tests/001.out"}], "SCHEMA_VIOLATION"),  # 非字符串
        (
            [{"id": "001", "input": "tests/001.in", "answer": "tests/001.out", "x": 1}],
            "SCHEMA_VIOLATION",
        ),  # 未知字段
        ([{"id": "../ev", "input": "tests/001.in", "answer": "tests/001.out"}], "SCHEMA_VIOLATION"),
    ],
)
async def test_case_structure_errors(tmp_path: Path, cases, code):
    expect_error(tmp_path, package({**BASE_MANIFEST, "cases": cases}), code)


async def test_missing_referenced_files(tmp_path: Path):
    # #4 引用文件缺失：input 与 answer 分码
    expect_error(tmp_path, package(files={"tests/001.in": None}), "CASE_FILE_MISSING")
    expect_error(tmp_path, package(files={"tests/001.out": None}), "CASE_ANSWER_MISSING")


@pytest.mark.parametrize(
    "ref",
    [
        "tests\\001.in",  # 反斜杠
        "C:tests/001.in",  # 盘符
        "/tests/001.in",  # 绝对路径
        "data/001.in",  # 非 tests/ 前缀
        "tests//001.in",  # 空段
        "tests/%2e%2e/001.in",  # URL 编码绕过
        "tests/../001.in",  # 点段穿越
    ],
)
async def test_path_semantics(tmp_path: Path, ref):
    # #6–#8 路径语义先于 Schema（pattern 之外也要 PATH_INVALID 而非 SCHEMA_VIOLATION）
    m = {
        **BASE_MANIFEST,
        "cases": [{"id": "001", "input": ref, "answer": "tests/001.out"}],
    }
    expect_error(tmp_path, package(m), "PATH_INVALID")


async def test_duplicate_normalized_path(tmp_path: Path):
    # #10 规范化后查重先于纯点段拒绝
    m = {
        **BASE_MANIFEST,
        "cases": [
            {"id": "001", "input": "tests/./001.in", "answer": "tests/001.out"},
            {"id": "002", "input": "tests/001.in", "answer": "tests/002.out"},
        ],
    }
    err = expect_error(tmp_path, package(m), "DUPLICATE_PATH")
    assert err.errors[0]["path"] == "cases[1].input"


async def test_dot_segment_rejected(tmp_path: Path):
    # 唯一的纯点段引用：规范化不重复，落到点段拒绝
    m = {
        **BASE_MANIFEST,
        "cases": [{"id": "001", "input": "tests/./only.in", "answer": "tests/001.out"}],
    }
    files = {"tests/only.in": b"x\n"}
    expect_error(tmp_path, package(m, files), "PATH_INVALID")


async def test_symlink_entry_rejected(tmp_path: Path):
    # #9 符号链接条目
    entries = {"manifest.json": json.dumps(BASE_MANIFEST).encode(), **BASE_FILES}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, payload in entries.items():
            if name == "tests/001.in":
                continue
            zf.writestr(name, payload)
        link = zipfile.ZipInfo("tests/001.in")
        link.external_attr = 0o120777 << 16  # S_IFLNK
        zf.writestr(link, "tests/001.out")
    expect_error(tmp_path, buf.getvalue(), "SYMLINK_NOT_ALLOWED")


@pytest.mark.parametrize("kind", ["dir", "device"])
async def test_non_regular_entries_rejected(tmp_path: Path, kind):
    # 目录项冒充 / 设备文件（§13.4 #15）
    entries = {"manifest.json": json.dumps(BASE_MANIFEST).encode(), **BASE_FILES}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, payload in entries.items():
            if name == "tests/001.in":
                continue
            zf.writestr(name, payload)
        if kind == "dir":
            zf.writestr(zipfile.ZipInfo("tests/001.in/"), b"")
        else:
            dev = zipfile.ZipInfo("tests/001.in")
            dev.external_attr = 0o020644 << 16  # S_IFCHR
            zf.writestr(dev, b"x")
    expect_error(tmp_path, buf.getvalue(), "FILE_TYPE_INVALID")


@pytest.mark.parametrize(
    "limits_kw,code",
    [
        ({"zip_max_bytes": 10}, "UPLOAD_TOO_LARGE"),
        ({"max_files": 2}, "TOO_MANY_FILES"),
        ({"max_cases": 1}, "TOO_MANY_CASES"),
    ],
)
async def test_limit_errors(tmp_path: Path, limits_kw, code):
    limits = replace(PackageLimits.from_settings(), **limits_kw)
    status = 413 if code == "UPLOAD_TOO_LARGE" else 422
    top = "UPLOAD_TOO_LARGE" if code == "UPLOAD_TOO_LARGE" else "TEST_SUITE_INVALID"
    expect_error(tmp_path, package(), code, top=top, status=status, limits=limits)


async def test_compression_bomb_rejected(tmp_path: Path):
    # 4 MiB 全零高度可压缩，真实解压累计触发压缩率上限 -> 413
    bomb = {"tests/001.in": b"\0" * (4 * 1024 * 1024)}
    m = {
        **BASE_MANIFEST,
        "cases": [{"id": "001", "input": "tests/001.in", "answer": "tests/001.out"}],
    }
    expect_error(tmp_path, package(m, bomb), "UPLOAD_TOO_LARGE", top="UPLOAD_TOO_LARGE", status=413)


async def test_bad_zip_rejected(tmp_path: Path):
    expect_error(tmp_path, b"this is not a zip", "SCHEMA_VIOLATION")


# ---------- R5：跨平台条目冲突与别名 ----------


def build_duplicate_zip(entries: list[tuple[str, bytes]]) -> bytes:
    """允许重复条目的构造器（zipfile 默认允许同名写入）。"""
    buf = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(buf, "w") as zf:
            for name, payload in entries:
                zf.writestr(name, payload)
    return buf.getvalue()


async def test_duplicate_entry_name_rejected(tmp_path: Path):
    payload = build_duplicate_zip(
        [
            ("manifest.json", json.dumps(BASE_MANIFEST).encode()),
            ("tests/001.in", b"1 2\n"),
            ("tests/001.in", b"9 9\n"),
            ("tests/001.out", b"3\n"),
            ("tests/002.in", b"-5 7\n"),
            ("tests/002.out", b"2\n"),
        ]
    )
    expect_error(tmp_path, payload, "DUPLICATE_PATH")


async def test_duplicate_manifest_rejected(tmp_path: Path):
    payload = build_duplicate_zip(
        [
            ("manifest.json", json.dumps(BASE_MANIFEST).encode()),
            ("manifest.json", json.dumps(BASE_MANIFEST).encode()),
            *BASE_FILES.items(),
        ]
    )
    expect_error(tmp_path, payload, "DUPLICATE_PATH")


async def test_case_insensitive_alias_rejected(tmp_path: Path):
    # tests/A.in 与 tests/a.in 在 Windows 上落盘为同一文件
    manifest = {
        **BASE_MANIFEST,
        "cases": [
            {"id": "001", "input": "tests/A.in", "answer": "tests/001.out"},
            {"id": "002", "input": "tests/a.in", "answer": "tests/002.out"},
        ],
    }
    payload = build_duplicate_zip(
        [
            ("manifest.json", json.dumps(manifest).encode()),
            ("tests/A.in", b"1 2\n"),
            ("tests/a.in", b"1 2\n"),
            ("tests/001.out", b"3\n"),
            ("tests/002.out", b"2\n"),
        ]
    )
    expect_error(tmp_path, payload, "DUPLICATE_PATH")


@pytest.mark.parametrize("name", ["tests/001.in.", "tests/001.in ", "tests/CON.in", "tests/com1"])
async def test_unportable_names_rejected(tmp_path: Path, name: str):
    payload = build_duplicate_zip(
        [
            ("manifest.json", json.dumps(BASE_MANIFEST).encode()),
            (name, b"x\n"),
            *BASE_FILES.items(),
        ]
    )
    expect_error(tmp_path, payload, "PATH_INVALID")


async def test_file_directory_prefix_conflict_rejected(tmp_path: Path):
    payload = build_duplicate_zip(
        [
            ("manifest.json", json.dumps(BASE_MANIFEST).encode()),
            ("tests/a", b"file\n"),
            ("tests/a/b.in", b"child\n"),
            *BASE_FILES.items(),
        ]
    )
    expect_error(tmp_path, payload, "DUPLICATE_PATH")


async def test_directory_entries_accepted(tmp_path: Path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.json", json.dumps(BASE_MANIFEST).encode())
        zf.writestr(zipfile.ZipInfo("tests/"), b"")
        for name, payload in BASE_FILES.items():
            zf.writestr(name, payload)
    outcome = validate_package(write_pkg(tmp_path, buf.getvalue()), tmp_path / "ex")
    assert outcome["report"]["case_count"] == 2


# ---------- 存储：原子发布、只读访问、GC ----------


async def test_atomic_publish_dedupes(tmp_path: Path):
    from app import storage

    root = storage.root_dir()
    before = set((root / "content").glob("*")) if (root / "content").is_dir() else set()
    (tmp_path / "ex1").mkdir(parents=True)
    (tmp_path / "ex1" / "f.txt").write_bytes(b"x")
    key1 = storage.atomic_publish(tmp_path / "ex1", "sha256:" + "ab" * 32)
    assert key1 == "content/" + "ab" * 32
    assert not (tmp_path / "ex1").exists()
    # 第二次同内容：复用既有目录并删除本次暂存
    (tmp_path / "ex2").mkdir(parents=True)
    (tmp_path / "ex2" / "f.txt").write_bytes(b"x")
    key2 = storage.atomic_publish(tmp_path / "ex2", "sha256:" + "ab" * 32)
    assert key2 == key1
    assert not (tmp_path / "ex2").exists()
    # 清理本测试创建的内容目录
    import shutil

    shutil.rmtree(root / "content" / ("ab" * 32), ignore_errors=True)
    after = set((root / "content").glob("*")) if (root / "content").is_dir() else set()
    assert after == before


async def test_read_test_file_blocks_traversal(tmp_path: Path):
    from app import storage

    root = storage.root_dir()
    target = root / "content" / ("cd" * 32) / "tests" / "001.in"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"1 2\n")
    key = "content/" + "cd" * 32
    try:
        assert storage.read_test_file(key, "tests/001.in") == b"1 2\n"
        with pytest.raises(AppError) as excinfo:
            storage.read_test_file(key, "../outside.txt")
        assert excinfo.value.status_code == 404
        with pytest.raises(AppError) as excinfo:
            storage.read_test_file(key, "tests/missing.in")
        assert excinfo.value.status_code == 404
        with pytest.raises(AppError) as excinfo:
            storage.read_test_file("../../etc", "passwd")
        assert excinfo.value.status_code == 404
    finally:
        import shutil

        shutil.rmtree(root / "content" / ("cd" * 32), ignore_errors=True)


async def test_gc_removes_orphans_keeps_referenced():
    from app import storage

    root = storage.root_dir()
    content_root = root / "content"
    content_root.mkdir(parents=True, exist_ok=True)
    old = time.time() - 72 * 3600

    # 孤立内容目录（超期、无 test_suites 引用）
    dead = content_root / ("de" * 32)
    dead.mkdir(parents=True, exist_ok=True)
    (dead / "manifest.json").write_bytes(b"{}")
    os.utime(dead, (old, old))
    # 有引用内容目录（suite 行被版本引用，超期也保留）
    kept = content_root / ("ee" * 32)
    kept.mkdir(parents=True, exist_ok=True)
    (kept / "manifest.json").write_bytes(b"{}")
    os.utime(kept, (old, old))
    # 超期临时文件
    stale_tmp = storage.tmp_dir() / "stale_upload.zip"
    stale_tmp.write_bytes(b"zip")
    os.utime(stale_tmp, (old, old))

    old_dt = datetime.now(UTC) - timedelta(hours=72)
    try:
        async with session_scope() as db:
            problem = Problem(
                slug="gc-problem", title="GC", difficulty="easy", visibility="private"
            )
            db.add(problem)
            await db.flush()
            suite_kept = SuiteModel(
                content_hash="sha256:" + "ee" * 32,
                storage_key="content/" + ("ee" * 32),
                manifest={"format_version": 1},
                case_count=1,
                file_count=2,
                total_bytes=10,
                created_at=old_dt,
            )
            suite_stale = SuiteModel(
                content_hash="sha256:" + "de" * 32,
                storage_key="content/" + ("de" * 32),
                manifest={"format_version": 1},
                case_count=1,
                file_count=2,
                total_bytes=10,
                created_at=old_dt,
            )
            db.add_all([suite_kept, suite_stale])
            await db.flush()
            db.add(
                ProblemVersion(
                    problem_id=problem.id,
                    version_no=1,
                    status="draft",
                    statement_md="s",
                    test_suite_id=suite_kept.id,
                )
            )

        # dry-run 只报告不动手
        async with session_scope() as db:
            counts = await storage.gc_test_data(db, grace_hours=24, dry_run=True)
        assert counts["tmp_removed"] >= 1
        assert counts["suites_removed"] == 1
        assert counts["content_removed"] == 1
        assert dead.exists() and kept.exists() and stale_tmp.exists()

        async with session_scope() as db:
            counts = await storage.gc_test_data(db, grace_hours=24)
        assert counts["suites_removed"] == 1
        assert counts["content_removed"] == 1
        assert not dead.exists()
        assert not stale_tmp.exists()
        # 有版本引用的套件与内容目录保留
        assert kept.exists()
        async with session_scope() as db:
            rows = (await db.execute(SuiteModel.__table__.select())).all()
            assert len(rows) == 1 and rows[0].storage_key == "content/" + ("ee" * 32)
    finally:
        import shutil

        shutil.rmtree(dead, ignore_errors=True)
        shutil.rmtree(kept, ignore_errors=True)
        stale_tmp.unlink(missing_ok=True)
