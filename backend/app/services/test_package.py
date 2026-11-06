"""测试数据包校验与摄取（API_CONTRACT §10.2/§13）。

校验顺序保证 §13.4 各非法样例得到契约指定错误码：路径语义先于 JSON Schema
（`../`、盘符、反斜杠得 `PATH_INVALID` 而非 `SCHEMA_VIOLATION`），规范化查重先于
纯点段拒绝（`tests/./a.in` 与 `tests/a.in` 重复得 `DUPLICATE_PATH`）。
"""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import unquote

from jsonschema import Draft202012Validator

from app.core.config import get_settings
from app.services.manifest_schema import MANIFEST_SCHEMA

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_CHUNK = 65536
#: 未引用文件告警上限（避免报告体失控）
_MAX_WARNINGS = 100


@dataclass
class PackageLimits:
    zip_max_bytes: int
    total_max_bytes: int
    file_max_bytes: int
    max_files: int
    max_cases: int
    ratio_max: int
    ratio_floor_bytes: int

    @classmethod
    def from_settings(cls) -> PackageLimits:
        s = get_settings()
        return cls(
            zip_max_bytes=s.upload_zip_max_bytes,
            total_max_bytes=s.upload_total_max_bytes,
            file_max_bytes=s.upload_file_max_bytes,
            max_files=s.upload_max_files,
            max_cases=s.upload_max_cases,
            ratio_max=s.upload_ratio_max,
            ratio_floor_bytes=s.upload_ratio_floor_bytes,
        )


class PackageError(Exception):
    """校验失败：顶层错误码 + 定位明细（§13.4）。"""

    def __init__(self, top_code: str, message: str, status_code: int, errors: list[dict[str, str]]):
        super().__init__(message)
        self.top_code = top_code
        self.message = message
        self.status_code = status_code
        self.errors = errors


def _invalid(detail_code: str, message: str, path: str | None = None) -> PackageError:
    err: dict[str, str] = {"code": detail_code, "message": message}
    if path is not None:
        err["path"] = path
    return PackageError("TEST_SUITE_INVALID", "数据包校验失败", 422, [err])


def _too_large(message: str) -> PackageError:
    return PackageError(
        "UPLOAD_TOO_LARGE",
        "数据包体积超出限制",
        413,
        [{"code": "UPLOAD_TOO_LARGE", "message": message}],
    )


def _raise(err: PackageError) -> NoReturn:
    raise err


def _check_path_semantics(value: str, locator: str) -> None:
    """基础安全校验（反斜杠、盘符、绝对路径、tests/ 前缀、空段），raw 与解码结果都查。"""
    for candidate in dict.fromkeys([value, unquote(value)]):
        if "\\" in candidate:
            _raise(_invalid("PATH_INVALID", "路径不允许包含反斜杠", locator))
        if re.match(r"^[A-Za-z]:", candidate):
            _raise(_invalid("PATH_INVALID", "路径不允许包含盘符", locator))
        if candidate.startswith("/"):
            _raise(_invalid("PATH_INVALID", "路径必须是相对路径", locator))
        if not candidate.startswith("tests/"):
            _raise(_invalid("PATH_INVALID", "引用路径必须位于 tests/ 下", locator))
        if any(seg == "" for seg in candidate.split("/")):
            _raise(_invalid("PATH_INVALID", "路径包含空段", locator))


def _normalize_ref(value: str, locator: str) -> str:
    """解码 -> 规范化 -> 归属与查重辅助；返回规范化路径。"""
    decoded = unquote(value)
    normalized = posixpath.normpath(decoded)
    if not normalized.startswith("tests/"):
        _raise(_invalid("PATH_INVALID", "规范化后引用路径必须位于 tests/ 下", locator))
    return normalized


def _check_dot_segments(value: str, locator: str) -> None:
    for seg in unquote(value).split("/"):
        if seg in (".", ".."):
            _raise(_invalid("PATH_INVALID", "路径段不允许为 . 或 ..", locator))


def validate_package(
    zip_path: Path,
    extract_dir: Path,
    limits: PackageLimits | None = None,
) -> dict[str, Any]:
    """校验并解压到 extract_dir，返回 outcome 字典。

    outcome = {report, content_hash, manifest, cases, extract_dir}
    失败抛 PackageError（调用方负责清理 extract_dir）。
    """
    limits = limits or PackageLimits.from_settings()

    zip_size = zip_path.stat().st_size
    if zip_size > limits.zip_max_bytes:
        _raise(_too_large(f"ZIP 超过 {limits.zip_max_bytes} 字节上限"))

    try:
        zf = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as exc:
        _raise(_invalid("SCHEMA_VIOLATION", f"ZIP 无法解析：{exc}"))

    with zf:
        infos = zf.infolist()
        regular = [i for i in infos if not i.is_dir()]
        if len(regular) > limits.max_files:
            _raise(_invalid("TOO_MANY_FILES", f"文件数超过 {limits.max_files} 上限"))
        header_total = 0
        for info in regular:
            if info.file_size > limits.file_max_bytes:
                _raise(_too_large("单文件解压大小超过上限"))
            header_total += info.file_size
        if header_total > limits.total_max_bytes:
            _raise(_too_large("解压总量超过上限"))

        by_name: dict[str, zipfile.ZipInfo] = {i.filename: i for i in infos}

        # manifest 必须在根
        manifest_info = by_name.get("manifest.json")
        if manifest_info is None or manifest_info.is_dir():
            _raise(_invalid("MANIFEST_NOT_FOUND", "manifest.json 必须位于 ZIP 根"))

        extract_dir.mkdir(parents=True, exist_ok=True)
        counters = {"total_bytes": 0}

        _extract_file(zf, manifest_info, extract_dir / "manifest.json", limits, counters)
        manifest_bytes = (extract_dir / "manifest.json").read_bytes()
        try:
            manifest = json.loads(manifest_bytes)
        except UnicodeDecodeError:
            _raise(_invalid("SCHEMA_VIOLATION", "manifest 不是合法 UTF-8", "manifest.json"))
        except json.JSONDecodeError as exc:
            _raise(
                _invalid(
                    "SCHEMA_VIOLATION",
                    f"JSON 语法错误（行 {exc.lineno} 列 {exc.colno}）：{exc.msg}",
                    "manifest.json",
                )
            )
        if not isinstance(manifest, dict):
            _raise(_invalid("SCHEMA_VIOLATION", "manifest 必须是 JSON 对象", "manifest.json"))

        # format_version 先于其余结构（#1）
        if "format_version" not in manifest:
            _raise(_invalid("SCHEMA_VIOLATION", "缺少 format_version", "format_version"))
        if type(manifest["format_version"]) is not int:
            _raise(_invalid("SCHEMA_VIOLATION", "format_version 必须是整数", "format_version"))
        if manifest["format_version"] != 1:
            _raise(
                _invalid("FORMAT_UNSUPPORTED", "不支持的 manifest format_version", "format_version")
            )

        # cases 基础（#2、#12）
        cases = manifest.get("cases")
        if not isinstance(cases, list):
            _raise(_invalid("SCHEMA_VIOLATION", "缺少 cases 或类型错误", "cases"))
        if len(cases) == 0:
            _raise(_invalid("CASE_COUNT_ZERO", "cases 不能为空"))
        if len(cases) > limits.max_cases:
            _raise(_invalid("TOO_MANY_CASES", f"测试点数超过 {limits.max_cases} 上限"))

        # 结构与 id（#3）
        for idx, case in enumerate(cases):
            locator = f"cases[{idx}]"
            if not isinstance(case, dict):
                _raise(_invalid("SCHEMA_VIOLATION", "case 必须是对象", locator))
            extra = set(case) - {"id", "input", "answer"}
            if extra:
                _raise(_invalid("SCHEMA_VIOLATION", f"case 含未知字段：{sorted(extra)}", locator))
            for key in ("id", "input", "answer"):
                if key not in case:
                    _raise(_invalid("SCHEMA_VIOLATION", f"缺少字段 {key}", f"{locator}.{key}"))
                if not isinstance(case[key], str):
                    _raise(_invalid("SCHEMA_VIOLATION", f"{key} 必须是字符串", f"{locator}.{key}"))
            if not _ID_PATTERN.match(case["id"]):
                _raise(_invalid("SCHEMA_VIOLATION", "id 格式不合法", f"{locator}.id"))

        seen_ids: dict[str, int] = {}
        for idx, case in enumerate(cases):
            cid = case["id"]
            if cid in seen_ids:
                _raise(_invalid("DUPLICATE_CASE_ID", f"case id 重复：{cid}", f"cases[{idx}].id"))
            seen_ids[cid] = idx

        # 路径语义（#6-#8） -> 规范化查重（#10） -> 纯点段拒绝
        ref_norm: dict[str, tuple[int, str]] = {}  # 规范路径 -> (case idx, 字段)
        for idx, case in enumerate(cases):
            for key in ("input", "answer"):
                locator = f"cases[{idx}].{key}"
                raw = case[key]
                _check_path_semantics(raw, locator)
                normalized = _normalize_ref(raw, locator)
                if normalized in ref_norm:
                    prev = ref_norm[normalized]
                    _raise(
                        _invalid(
                            "DUPLICATE_PATH",
                            f"规范化后路径重复：{normalized}（与 cases[{prev[0]}].{prev[1]} 相同）",
                            locator,
                        )
                    )
                ref_norm[normalized] = (idx, key)

        for idx, case in enumerate(cases):
            for key in ("input", "answer"):
                _check_dot_segments(case[key], f"cases[{idx}].{key}")

        # JSON Schema 兜底（§13.2 必要非充分条件）
        schema_errors = sorted(
            Draft202012Validator(MANIFEST_SCHEMA).iter_errors(manifest),
            key=lambda e: [str(p) for p in e.absolute_path],
        )
        if schema_errors:
            detail = [
                {
                    "code": "SCHEMA_VIOLATION",
                    "message": e.message,
                    "path": ".".join(str(p) for p in e.absolute_path) or "$",
                }
                for e in schema_errors
            ]
            _raise(PackageError("TEST_SUITE_INVALID", "数据包校验失败", 422, detail))

        # 文件存在与类型（#4、#5、#9、#15）
        for normalized, (idx, key) in ref_norm.items():
            locator = f"cases[{idx}].{key}"
            entry = by_name.get(normalized)
            if entry is None:
                if by_name.get(normalized + "/") is not None:
                    _raise(
                        _invalid("FILE_TYPE_INVALID", f"引用目标是目录项：{normalized}", locator)
                    )
                code = "CASE_FILE_MISSING" if key == "input" else "CASE_ANSWER_MISSING"
                _raise(_invalid(code, f"ZIP 中不存在引用文件：{normalized}", locator))
            # external_attr 高 16 位是 Unix mode；部分打包工具只写权限位（无 S_IFMT），
            # 这类（含 DOS 普通文件 mode=0）按普通文件处理。
            mode = entry.external_attr >> 16
            file_type = stat.S_IFMT(mode)
            if file_type:
                if stat.S_ISLNK(mode):
                    _raise(
                        _invalid(
                            "SYMLINK_NOT_ALLOWED",
                            f"不允许符号链接条目：{normalized}",
                            locator,
                        )
                    )
                if not stat.S_ISREG(mode):
                    _raise(_invalid("FILE_TYPE_INVALID", f"非普通文件条目：{normalized}", locator))

        # 流式解压被引用文件（真实字节计数、压缩率上限）
        case_rows: list[dict[str, Any]] = []
        file_digests: dict[str, str] = {}
        for normalized, (_idx, _key) in sorted(ref_norm.items(), key=lambda kv: kv[1]):
            info = by_name[normalized]
            dest = extract_dir / normalized
            file_digests[normalized] = _extract_file(zf, info, dest, limits, counters)

        for idx, case in enumerate(cases):
            in_norm = _normalize_ref(case["input"], f"cases[{idx}].input")
            ans_norm = _normalize_ref(case["answer"], f"cases[{idx}].answer")
            case_rows.append(
                {
                    "case_key": case["id"],
                    "ordinal": idx + 1,
                    "input_key": in_norm,
                    "answer_key": ans_norm,
                    "input_bytes": (extract_dir / in_norm).stat().st_size,
                    "answer_bytes": (extract_dir / ans_norm).stat().st_size,
                    "input_sha256": file_digests[in_norm],
                    "answer_sha256": file_digests[ans_norm],
                }
            )

        # 未引用文件告警（§13.1）
        warnings: list[dict[str, str]] = []
        referenced = set(ref_norm)
        overflow = 0
        for info in infos:
            if info.is_dir() or info.filename == "manifest.json" or info.filename in referenced:
                continue
            if len(warnings) >= _MAX_WARNINGS:
                overflow += 1
                continue
            warnings.append(
                {
                    "code": "UNREFERENCED_FILE",
                    "message": "未被引用的文件，不入测试集",
                    "path": info.filename,
                }
            )
        if overflow:
            warnings.append(
                {"code": "UNREFERENCED_FILE", "message": f"另有 {overflow} 个未引用文件未列出"}
            )

        content_hash = _content_hash(manifest_bytes, file_digests)
        report = {
            "ok": True,
            "case_count": len(cases),
            "file_count": len(file_digests),
            "total_bytes": counters["total_bytes"],
            "content_hash": content_hash,
            "manifest": {"format_version": manifest["format_version"]},
            "errors": [],
            "warnings": warnings,
        }
        return {
            "report": report,
            "content_hash": content_hash,
            "manifest": manifest,
            "cases": case_rows,
            "extract_dir": extract_dir,
        }


def _extract_file(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    dest: Path,
    limits: PackageLimits,
    counters: dict[str, int],
) -> str:
    """流式解压单个条目：按真实写入字节执行单文件/总量/压缩率上限，返回内容 sha256。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    file_bytes = 0
    with zf.open(info) as src, dest.open("wb") as dst:
        while chunk := src.read(_CHUNK):
            file_bytes += len(chunk)
            counters["total_bytes"] += len(chunk)
            if file_bytes > limits.file_max_bytes:
                _raise(_too_large("单文件解压大小超过上限"))
            if counters["total_bytes"] > limits.total_max_bytes:
                _raise(_too_large("解压总量超过上限"))
            if file_bytes > limits.ratio_floor_bytes:
                compressed = max(1, info.compress_size)
                if file_bytes / compressed > limits.ratio_max:
                    _raise(_too_large("解压压缩率异常，疑似压缩炸弹"))
            digest.update(chunk)
            dst.write(chunk)
    return digest.hexdigest()


def _content_hash(manifest_bytes: bytes, file_digests: dict[str, str]) -> str:
    digest = hashlib.sha256()
    digest.update(b"manifest\n")
    digest.update(hashlib.sha256(manifest_bytes).digest())
    for path in sorted(file_digests):
        digest.update(b"\n")
        digest.update(path.encode())
        digest.update(file_digests[path].encode())
    return "sha256:" + digest.hexdigest()
