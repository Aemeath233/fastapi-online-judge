"""测试数据归档：按内容目录构建、安全解包与成员校验。

归档结构沿用 v1（``testdata/<storage_key>/...``），因此旧备份可直接恢复。
解包只接受暂存范围内的普通文件与目录，拒绝绝对路径、``..``、符号链接与设备文件。
"""

from __future__ import annotations

import hashlib
import os
import tarfile
from pathlib import Path

from app.backup.manifest import is_regular_file, sha256_file
from app.backup.pg import BackupError

ARCHIVE_ROOT_NAME = "testdata"
MAX_MEMBERS = 200_000


def _arcname(storage_key: str, relative: str) -> str:
    return "/".join([ARCHIVE_ROOT_NAME, storage_key, *relative.replace("\\", "/").split("/")])


def _within(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    resolved_root = root.resolve()
    if candidate != resolved_root and resolved_root not in candidate.parents:
        raise BackupError("archive", f"测试数据路径越界：{relative[:120]}")
    return candidate


def build_archive(
    out: Path, test_root: Path, storage_keys: list[str]
) -> dict[str, tuple[int, str]]:
    """把快照中的测试集内容写入归档，返回 ``{成员名: (字节, sha256)}``。

    只收录数据库快照引用的内容目录；临时上传目录不进入归档。
    """
    expected: dict[str, tuple[int, str]] = {}
    with tarfile.open(out, "w:gz", compresslevel=6) as tar:
        for storage_key in sorted(set(storage_keys)):
            suite_dir = _within(test_root, storage_key)
            if not suite_dir.is_dir():
                raise BackupError("archive", f"缺少测试集内容目录：{storage_key[:120]}")
            info = tar.gettarinfo(str(suite_dir), arcname=f"{ARCHIVE_ROOT_NAME}/{storage_key}")
            tar.addfile(info)
            for dirpath, dirnames, filenames in os.walk(suite_dir):
                dirnames.sort()
                for dirname in dirnames:
                    full = Path(dirpath) / dirname
                    if full.is_symlink():
                        raise BackupError("archive", f"测试数据含符号链接：{full.name}")
                    rel = full.relative_to(suite_dir).as_posix()
                    tar.addfile(
                        tar.gettarinfo(
                            str(full), arcname=f"{ARCHIVE_ROOT_NAME}/{storage_key}/{rel}"
                        )
                    )
                for filename in sorted(filenames):
                    full = Path(dirpath) / filename
                    if not is_regular_file(full):
                        raise BackupError("archive", f"测试数据含非普通文件：{full.name}")
                    rel = full.relative_to(suite_dir).as_posix()
                    name = f"{ARCHIVE_ROOT_NAME}/{storage_key}/{rel}"
                    info = tar.gettarinfo(str(full), arcname=name)
                    with full.open("rb") as handle:
                        tar.addfile(info, handle)
                    expected[name] = (full.stat().st_size, sha256_file(full))
    return expected


def verify_archive(archive: Path, expected: dict[str, tuple[int, str]]) -> None:
    """重新读取归档，逐成员核对集合、字节数与 SHA256。"""
    seen: set[str] = set()
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar:
                if member.isdir():
                    continue
                if not member.isfile():
                    raise BackupError("archive", f"归档含非普通成员：{member.name[:120]}")
                if member.name not in expected:
                    raise BackupError("archive", f"归档含快照外成员：{member.name[:120]}")
                size, digest = expected[member.name]
                if member.size != size:
                    raise BackupError("archive", f"归档成员字节数不符：{member.name[:120]}")
                handle = tar.extractfile(member)
                if handle is None:
                    raise BackupError("archive", f"归档成员不可读：{member.name[:120]}")
                hasher = hashlib.sha256()
                while block := handle.read(1024 * 1024):
                    hasher.update(block)
                if hasher.hexdigest() != digest:
                    raise BackupError("archive", f"归档成员 SHA256 不符：{member.name[:120]}")
                seen.add(member.name)
    except (tarfile.TarError, OSError) as exc:
        raise BackupError("archive", f"归档无法读取：{exc}") from None
    missing = set(expected) - seen
    if missing:
        raise BackupError(
            "archive", f"归档缺少 {len(missing)} 个文件（首个：{sorted(missing)[0][:120]}）"
        )


def _safe_members(tar: tarfile.TarFile) -> list[tarfile.TarInfo]:
    members: list[tarfile.TarInfo] = []
    names: set[str] = set()
    for member in tar:
        if len(members) >= MAX_MEMBERS:
            raise BackupError("extract", f"归档成员过多（超过 {MAX_MEMBERS}）")
        name = member.name.replace("\\", "/")
        parts = [part for part in name.split("/") if part not in ("", ".")]
        if name.startswith("/") or (len(name) > 1 and name[1] == ":") or ".." in parts:
            raise BackupError("extract", f"归档成员路径非法：{member.name[:120]}")
        if not (member.isfile() or member.isdir()):
            raise BackupError("extract", f"归档成员不是普通文件或目录：{member.name[:120]}")
        key = name.casefold() if os.name == "nt" else name
        if key in names:
            raise BackupError("extract", f"归档成员重复：{member.name[:120]}")
        names.add(key)
        members.append(member)
    return members


def extract_archive(archive: Path, dest: Path) -> Path:
    """解包到独立暂存目录，返回测试数据根（含 ``content/``）。"""
    dest.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(archive, "r:gz") as tar:
            members = _safe_members(tar)
            tar.extractall(dest, members=members, filter="data")
    except BackupError:
        raise
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise BackupError("extract", f"归档解包失败：{exc}") from None

    nested = dest / ARCHIVE_ROOT_NAME
    if nested.is_dir() and (nested / "content").is_dir():
        return nested
    if (dest / "content").is_dir():
        return dest
    # 没有 content/ 的归档（例如仅含套件清单）仍交给逐文件校验给出缺失结论
    return nested if nested.is_dir() else dest
