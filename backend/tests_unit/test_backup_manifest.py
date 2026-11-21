"""备份清单、归档安全解包与凭据脱敏的纯逻辑回归（A7R.1–A7R.3）。

不连接数据库：用临时目录与构造的 facts/归档覆盖边界，真实脚本行为由
``tests/test_p6r_backup.py`` 在目标栈上验证。
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import tarfile
from pathlib import Path

import pytest

from app.backup.archive import extract_archive
from app.backup.manifest import load_manifest, verify_product_file
from app.backup.pg import BackupError, PgTarget, Redactor
from app.backup.restore import _verify_files


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _write_manifest(root: Path, payload: dict) -> None:
    (root / "manifest.json").write_text(json.dumps(payload), encoding="utf-8")


def _manifest(files: dict | None = None) -> dict:
    return {
        "format_version": 2,
        "files": files
        or {
            "db.dump": {"sha256": "a" * 64, "bytes": 10},
            "testdata.tar.gz": {"sha256": "b" * 64, "bytes": 20},
        },
    }


def test_manifest_requires_both_products_and_valid_metadata(tmp_path):
    _write_manifest(tmp_path, _manifest())
    assert load_manifest(tmp_path)["format_version"] == 2

    # v1 清单（无逐文件元数据）仍可读取
    legacy = _manifest()
    legacy["format_version"] = 1
    legacy["database_url_sanitized"] = "postgresql://***@host/db"
    _write_manifest(tmp_path, legacy)
    assert load_manifest(tmp_path)["format_version"] == 1

    broken = _manifest()
    broken["files"].pop("testdata.tar.gz")
    _write_manifest(tmp_path, broken)
    with pytest.raises(BackupError, match="缺少产物"):
        load_manifest(tmp_path)

    bad_sha = _manifest()
    bad_sha["files"]["db.dump"]["sha256"] = "not-a-sha"
    _write_manifest(tmp_path, bad_sha)
    with pytest.raises(BackupError, match="SHA256 格式无效"):
        load_manifest(tmp_path)

    negative = _manifest()
    negative["files"]["db.dump"]["bytes"] = -1
    _write_manifest(tmp_path, negative)
    with pytest.raises(BackupError, match="字节数无效"):
        load_manifest(tmp_path)

    unsupported = _manifest()
    unsupported["format_version"] = 99
    _write_manifest(tmp_path, unsupported)
    with pytest.raises(BackupError, match="不支持的备份格式版本"):
        load_manifest(tmp_path)


@pytest.mark.parametrize(
    ("value", "accepted"),
    [
        ("a" * 64, True),
        ("A" * 64, False),
        ("a" * 64 + "\n", False),
        ("a" * 63, False),
        ("a" * 65, False),
        ("g" * 64, False),
        (123, False),
        (["a" * 64], False),
        (None, False),
        (True, False),
    ],
)
def test_manifest_sha256_requires_strict_lowercase_hex(tmp_path, value, accepted):
    """SHA256 必须是字符串且完整匹配 64 位小写十六进制（A7R.7）。"""
    _write_manifest(tmp_path, _manifest())
    data = _manifest()
    data["files"]["db.dump"]["sha256"] = value
    _write_manifest(tmp_path, data)
    if accepted:
        assert load_manifest(tmp_path)["files"]["db.dump"]["sha256"] == value
    else:
        with pytest.raises(BackupError, match="SHA256 格式无效"):
            load_manifest(tmp_path)


def test_verify_product_file_detects_size_and_hash_mismatch(tmp_path):
    payload = b"dump-bytes"
    (tmp_path / "db.dump").write_bytes(payload)
    meta = {"sha256": _sha(payload), "bytes": len(payload)}
    verify_product_file(tmp_path, "db.dump", meta, stage="manifest")

    with pytest.raises(BackupError, match="字节数不符"):
        verify_product_file(tmp_path, "db.dump", {**meta, "bytes": 1}, stage="manifest")
    with pytest.raises(BackupError, match="SHA256 不符"):
        verify_product_file(tmp_path, "db.dump", {**meta, "sha256": "b" * 64}, stage="manifest")
    with pytest.raises(BackupError, match="缺失或不是普通文件"):
        verify_product_file(tmp_path, "missing.dump", meta, stage="manifest")


def _tar(members: list[tuple[str, bytes | None]]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, payload in members:
            if payload is None:  # 符号链接
                info = tarfile.TarInfo(name)
                info.type = tarfile.SYMTYPE
                info.linkname = "/etc/passwd"
                tar.addfile(info)
                continue
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("members", "message"),
    [
        ([("../evil.in", b"x")], "路径非法"),
        ([("/etc/evil.in", b"x")], "路径非法"),
        ([("testdata/content/a/link", None)], "不是普通文件或目录"),
        (
            [("testdata/content/a/f.in", b"1"), ("testdata/content/a/f.in", b"2")],
            "成员重复",
        ),
    ],
)
def test_extract_archive_rejects_unsafe_members(tmp_path, members, message):
    archive = tmp_path / "bad.tar.gz"
    archive.write_bytes(_tar(members))
    with pytest.raises(BackupError, match=message):
        extract_archive(archive, tmp_path / "out")


def test_extract_archive_accepts_normal_layout(tmp_path):
    archive = tmp_path / "ok.tar.gz"
    archive.write_bytes(_tar([("testdata/content/abc/tests/001.in", b"1 2\n")]))
    root = extract_archive(archive, tmp_path / "out")
    assert root.name == "testdata"
    assert (root / "content/abc/tests/001.in").read_bytes() == b"1 2\n"


def _facts(storage_key: str, suite_id: int, payload: bytes, answer: bytes) -> dict:
    return {
        "suites": [{"id": suite_id, "storage_key": storage_key, "case_count": 1}],
        "cases": [
            {
                "suite_id": suite_id,
                "storage_key": storage_key,
                "case_key": "001",
                "input_key": "tests/001.in",
                "answer_key": "tests/001.out",
                "input_bytes": len(payload),
                "answer_bytes": len(answer),
                "input_sha256": _sha(payload),
                "answer_sha256": _sha(answer),
            }
        ],
    }


def _materialize(root: Path, storage_key: str, payload: bytes, answer: bytes) -> None:
    suite = root / storage_key
    (suite / "tests").mkdir(parents=True)
    (suite / "manifest.json").write_text("{}", encoding="utf-8")
    (suite / "tests/001.in").write_bytes(payload)
    (suite / "tests/001.out").write_bytes(answer)


def test_verify_files_allows_zero_byte_and_checks_hash(tmp_path):
    root = tmp_path / "data"
    _materialize(root, "content/abc", b"", b"3\n")
    verified = _verify_files(root, _facts("content/abc", 1, b"", b"3\n"), stage="verify")
    assert len(verified) == 2
    assert {item["kind"] for item in verified} == {"input", "answer"}
    assert any(item["bytes"] == 0 for item in verified)

    (root / "content/abc/tests/001.out").write_bytes(b"4\n")
    with pytest.raises(BackupError, match="SHA256 不符"):
        _verify_files(root, _facts("content/abc", 1, b"", b"3\n"), stage="verify")

    (root / "content/abc/tests/001.in").unlink()
    with pytest.raises(BackupError, match="缺失或不是普通文件"):
        _verify_files(root, _facts("content/abc", 1, b"", b"3\n"), stage="verify")


def test_verify_files_counts_shared_storage_key_per_suite(tmp_path):
    """两个测试集可共用同一内容目录（去重），计数按套件 ID 而非内容键。"""
    root = tmp_path / "data"
    _materialize(root, "content/shared", b"1 2\n", b"3\n")
    facts = _facts("content/shared", 1, b"1 2\n", b"3\n")
    second = _facts("content/shared", 2, b"1 2\n", b"3\n")
    facts["suites"].extend(second["suites"])
    facts["cases"].extend(second["cases"])
    verified = _verify_files(root, facts, stage="verify")
    assert len(verified) == 4

    facts["suites"][1]["case_count"] = 2
    with pytest.raises(BackupError, match="测试集行与测试点不一致"):
        _verify_files(root, facts, stage="verify")


def test_pg_target_and_redactor_hide_credentials():
    url = "postgresql+psycopg://oj:p%40ss-word@db.local:5433/oj?sslmode=require"
    target = PgTarget.parse(url)
    assert target.label == "db.local:5433/oj"
    assert target.database == "oj"
    assert target.password == "p@ss-word"
    assert target.sslmode == "require"
    assert "oj" not in target.label.split("/")[0].split(":")[0]

    redactor = Redactor.for_target(target, url)
    leaked = f"connect failed: {url} password=p@ss-word encoded=p%40ss-word"
    cleaned = redactor(leaked)
    assert "p@ss-word" not in cleaned
    assert "p%40ss-word" not in cleaned
    assert "postgresql+psycopg://" not in cleaned
    assert "connect failed" in cleaned


def _state_payload(**overrides) -> dict:
    from app.backup.restore import STATE_VERSION

    payload = {
        "state_version": STATE_VERSION,
        "attempt_id": "11111111-2222-3333-4444-555555555555",
        "backup": {"db.dump": "a" * 64, "testdata.tar.gz": "b" * 64},
        "target": {"database": "db.local:5432/oj", "dir": "/srv/oj/testdata"},
        "stage": "database_restored",
    }
    payload.update(overrides)
    return payload


def test_state_identity_requires_attempt_and_both_artifacts():
    """状态只在同尝试、同备份（两个产物）、同目标时可继承（A7R.7/R6）。"""
    from app.backup.restore import _state_matches

    backup = {"db.dump": "a" * 64, "testdata.tar.gz": "b" * 64}
    target = {"database": "db.local:5432/oj", "dir": "/srv/oj/testdata"}

    assert _state_matches(_state_payload(), backup, target)
    # 仅归档变化即视为另一份备份
    other_archive = {"db.dump": "a" * 64, "testdata.tar.gz": "c" * 64}
    assert not _state_matches(_state_payload(), other_archive, target)
    # 目标目录或数据库不同
    assert not _state_matches(_state_payload(), backup, {**target, "dir": "/srv/other/testdata"})
    assert not _state_matches(_state_payload(), backup, {**target, "database": "db.local:5432/oj2"})
    # 没有可核实的尝试身份或版本不符
    assert not _state_matches(_state_payload(attempt_id="not-a-uuid"), backup, target)
    assert not _state_matches(_state_payload(state_version=1), backup, target)
    assert not _state_matches(None, backup, target)


def test_manifest_rejects_non_utf8_bytes(tmp_path):
    """非 UTF-8 清单按解析失败处理，调用方据此跳过而不是崩溃（A7R.7/R8）。"""
    (tmp_path / "manifest.json").write_bytes(b'{"format_version": 2, "\xff\xfe": 1}')
    with pytest.raises(BackupError, match="无法解析"):
        load_manifest(tmp_path)


def test_dir_object_identity_is_bound_to_the_directory_object(tmp_path):
    """覆盖授权只认文件系统目录对象；复制件、旧版摘要都不能授权替换（A7R.7）。"""
    from app.backup.restore import _dir_object_identity, _identity_matches, _stored_identity

    root = tmp_path / "data"
    root.mkdir()
    (root / "content").mkdir()
    (root / "content" / "a.in").write_bytes(b"1 2\n")
    identity = _dir_object_identity(root)
    assert identity is not None and identity["kind"] == "fs-object"
    assert _identity_matches(identity, _dir_object_identity(root))
    # 状态往返后仍是同一身份
    assert _stored_identity(json.loads(json.dumps(identity))) == identity

    clone = tmp_path / "clone"
    clone.mkdir()
    (clone / "content").mkdir()
    (clone / "content" / "a.in").write_bytes(b"1 2\n")
    clone_identity = _dir_object_identity(clone)
    assert clone_identity is not None
    assert clone_identity != identity
    assert not _identity_matches(identity, clone_identity)

    # 旧版字符串摘要（tree:/attempt:）、缺字段、类型不符都不授权
    assert not _identity_matches(None, identity)
    assert not _identity_matches("tree:" + "0" * 64, identity)
    assert not _identity_matches("attempt:11111111-2222-3333-4444-555555555555", identity)
    assert not _identity_matches({"kind": "fs-object"}, identity)
    assert not _identity_matches({"kind": "fs-object", "device": True, "inode": 1}, identity)
    assert _stored_identity("tree:" + "0" * 64) is None

    # 非目录、链接或读取失败不能产生身份
    file_path = tmp_path / "plain.txt"
    file_path.write_text("x", encoding="utf-8")
    assert _dir_object_identity(file_path) is None
    assert _dir_object_identity(tmp_path / "missing") is None
    link = tmp_path / "link"
    try:
        os.symlink(tmp_path, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        link = None
    if link is not None:
        assert _dir_object_identity(link) is None
