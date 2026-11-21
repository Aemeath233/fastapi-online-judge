"""备份清单（manifest）读写与产物校验。

v2 新增同快照导出的逐测试点元数据与安全目标标识；v1 清单没有逐文件元数据，
恢复时以数据库转储中的事实为准，因此仍可直接恢复。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Any

from app.backup.pg import BackupError

FORMAT_VERSION = 2
PRODUCT_FILES = ("db.dump", "testdata.tar.gz")
# 只接受完整的 64 位小写十六进制；用 fullmatch，避免 ``$`` 容忍尾随换行。
_SHA256_RE = re.compile(r"[0-9a-f]{64}")


def _sha256_value(meta: dict[str, Any], name: str, *, stage: str) -> str:
    """字段必须是字符串且完整匹配 64 位小写十六进制。"""
    value = meta.get("sha256")
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        raise BackupError(stage, f"{name} 的 SHA256 格式无效")
    return value


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(chunk_size):
            digest.update(block)
    return digest.hexdigest()


def is_regular_file(path: Path) -> bool:
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except OSError:
        return False


def file_meta(path: Path) -> dict[str, Any]:
    return {"sha256": sha256_file(path), "bytes": path.stat().st_size}


def verify_product_file(backup_dir: Path, name: str, meta: dict[str, Any], *, stage: str) -> None:
    """按清单核对产物：普通文件、字节数与 SHA256 都必须一致。"""
    path = backup_dir / name
    if not is_regular_file(path):
        raise BackupError(stage, f"备份产物缺失或不是普通文件：{name}")
    expected_bytes = int(meta.get("bytes", -1))
    expected_sha = _sha256_value(meta, name, stage=stage)
    actual_bytes = path.stat().st_size
    if actual_bytes != expected_bytes:
        raise BackupError(stage, f"{name} 字节数不符（清单 {expected_bytes}，实际 {actual_bytes}）")
    actual_sha = sha256_file(path)
    if actual_sha != expected_sha:
        raise BackupError(stage, f"{name} SHA256 不符")


def write_manifest(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def load_manifest(backup_dir: Path) -> dict[str, Any]:
    path = backup_dir / "manifest.json"
    if not is_regular_file(path):
        raise BackupError("manifest", f"缺少备份清单：{backup_dir / 'manifest.json'}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # UnicodeDecodeError 也是 ValueError
        raise BackupError("manifest", f"备份清单无法解析：{exc}") from None
    if not isinstance(data, dict):
        raise BackupError("manifest", "备份清单结构无效")
    version = data.get("format_version")
    if version not in (1, FORMAT_VERSION):
        raise BackupError("manifest", f"不支持的备份格式版本：{version}")
    files = data.get("files")
    if not isinstance(files, dict):
        raise BackupError("manifest", "备份清单缺少 files")
    for name in PRODUCT_FILES:
        meta = files.get(name)
        if not isinstance(meta, dict):
            raise BackupError("manifest", f"备份清单缺少产物：{name}")
        _sha256_value(meta, name, stage="manifest")
        if not isinstance(meta.get("bytes"), int) or meta["bytes"] < 0:
            raise BackupError("manifest", f"{name} 的字节数无效")
    return data
