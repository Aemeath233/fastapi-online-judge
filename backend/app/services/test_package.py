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
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import unquote
from zlib import error as ZlibError

from jsonschema import Draft202012Validator
from pydantic import ValidationError
from pydantic_core import ErrorDetails

from app.core.config import get_settings
from app.core.errors import AppError
from app.schemas.attachment import ATTACHMENT_COUNT, ATTACHMENT_FILE_BYTES, ATTACHMENT_TOTAL_BYTES
from app.schemas.problem import ProblemPackageConfig, SampleInput
from app.services.attachments import file_extension, image_type
from app.services.manifest_schema import MANIFEST_SCHEMA
from app.services.statement_layout import (
    SampleDirective,
    parse_statement,
    resolve_statement_samples,
)

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_IMPORT_CASE_PATH = re.compile(r"tests/([A-Za-z0-9][A-Za-z0-9_.-]{0,63})\.(in|out)")
_IMPORT_SAMPLE_PATH = re.compile(r"samples/([A-Za-z0-9][A-Za-z0-9_.-]{0,63})\.(in|out)")
_NATURAL_PART_RE = re.compile(r"([0-9]+)")
_IMPORT_TEXT_LIMIT = 256 * 1024
_IMPORT_DOCUMENTS = ("problem.json", "statement.md")
_IMPORT_DOCS_OPTIONAL = ("README.md", "AI_GUIDE.md")
_ATTACHMENT_ROOT = "attachments/"
_SAMPLE_ROOT = "samples/"
_MAX_SAMPLES = 20
_CHUNK = 65536
#: 未引用文件告警上限（避免报告体失控）
_MAX_WARNINGS = 100
#: Windows 保留设备名（跨平台可移植性约束，含带扩展名写法）
_RESERVED_WINDOWS_NAMES = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}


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


def _too_large(message: str, path: str | None = None) -> PackageError:
    error = {"code": "UPLOAD_TOO_LARGE", "message": message}
    if path is not None:
        error["path"] = path
    return PackageError(
        "UPLOAD_TOO_LARGE",
        "数据包体积超出限制",
        413,
        [error],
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


def _portable_entry_key(name: str, *, is_dir: bool) -> str:
    """ZIP 条目名的跨平台归一化键（保留原文用于显示，键用于冲突检测）。

    规则：逐段 NFC + casefold；拒绝空段/`.`/`..`/反斜杠/尾随点或空格/Windows 设备名。
    """
    raw = name[:-1] if is_dir and name.endswith("/") else name
    if not raw:
        _raise(_invalid("PATH_INVALID", "ZIP 条目名为空", f"zip:{name}"))
    parts: list[str] = []
    for seg in raw.split("/"):
        if seg in ("", ".", ".."):
            _raise(_invalid("PATH_INVALID", "条目名包含空段或点段", f"zip:{name}"))
        if "\\" in seg:
            _raise(_invalid("PATH_INVALID", "条目名不允许包含反斜杠", f"zip:{name}"))
        if seg.endswith((" ", ".")):
            _raise(_invalid("PATH_INVALID", "条目名不允许尾随空格或点", f"zip:{name}"))
        if seg.split(".")[0].casefold() in _RESERVED_WINDOWS_NAMES:
            _raise(_invalid("PATH_INVALID", "条目名使用了 Windows 保留设备名", f"zip:{name}"))
        parts.append(unicodedata.normalize("NFC", seg).casefold())
    return "/".join(parts)


def _check_entry_collisions(infos: list[zipfile.ZipInfo]) -> None:
    """建立文件名索引前扫描全部条目：重复、大小写别名、文件/目录前缀冲突。"""
    seen: dict[str, str] = {}
    files: set[str] = set()
    manifest_entries = 0
    for info in infos:
        name = info.filename
        locator = f"zip:{name}"
        key = _portable_entry_key(name, is_dir=info.is_dir())
        if key in seen:
            _raise(
                _invalid(
                    "DUPLICATE_PATH",
                    f"ZIP 条目归一化后重复：{name}（与 {seen[key]} 冲突）",
                    locator,
                )
            )
        if key == "manifest.json":
            manifest_entries += 1
            if manifest_entries > 1:
                _raise(_invalid("DUPLICATE_PATH", "manifest.json 重复出现", locator))
        seen[key] = name
        if not info.is_dir():
            files.add(key)
    # 文件被用作目录（a 与 a/b 同时存在）
    for key in sorted(files):
        segments = key.split("/")
        for idx in range(1, len(segments)):
            prefix = "/".join(segments[:idx])
            if prefix in files:
                _raise(
                    _invalid(
                        "DUPLICATE_PATH",
                        f"文件与目录前缀冲突：{seen[prefix]} vs {seen[key]}",
                        f"zip:{seen[key]}",
                    )
                )


def _file_meta(path: Path) -> tuple[int, str]:
    """从实际落盘文件重算大小与 SHA256（用于与解压流摘要交叉校验）。"""
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def _natural_key(name: str) -> list[tuple[int, int | str]]:
    """自然排序键：把连续数字段按整数比较，其余按小写文本比较（1, 2, 10）。"""
    parts: list[tuple[int, int | str]] = []
    for seg in _NATURAL_PART_RE.split(name.casefold()):
        if not seg:
            continue
        if seg.isdigit():
            parts.append((0, int(seg)))
        else:
            parts.append((1, seg))
    return parts


def _read_zip_text(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    limits: PackageLimits,
    counters: dict[str, int],
    *,
    max_bytes: int = _IMPORT_TEXT_LIMIT,
) -> str:
    """在内存流中校验大小、压缩率与 UTF-8，不落盘临时文件。"""
    if info.file_size > max_bytes or info.file_size > limits.file_max_bytes:
        cap = min(max_bytes, limits.file_max_bytes)
        _raise(_too_large(f"文件为 {info.file_size} 字节，上限为 {cap} 字节", info.filename))
    chunks: list[bytes] = []
    file_bytes = 0
    try:
        with zf.open(info) as src:
            while chunk := src.read(_CHUNK):
                file_bytes += len(chunk)
                counters["total_bytes"] += len(chunk)
                cap = min(max_bytes, limits.file_max_bytes)
                if file_bytes > cap:
                    _raise(_too_large(f"文件解压大小超过 {cap} 字节。", info.filename))
                if counters["total_bytes"] > limits.total_max_bytes:
                    msg = f"解压总量超过 {limits.total_max_bytes} 字节。"
                    _raise(_too_large(msg, info.filename))
                if file_bytes > limits.ratio_floor_bytes:
                    ratio = file_bytes / max(1, info.compress_size)
                    if ratio > limits.ratio_max:
                        msg = (
                            f"解压体积已达压缩后体积的 {ratio:g} 倍，"
                            f"上限为 {limits.ratio_max} 倍。"
                        )
                        _raise(_too_large(msg, info.filename))
                chunks.append(chunk)
    except (zipfile.BadZipFile, EOFError, RuntimeError, ZlibError) as exc:
        raise _invalid(
            "SCHEMA_VIOLATION", "此文件无法解压，请检查源文件并重新打包。", info.filename
        ) from exc
    try:
        text = b"".join(chunks).decode("utf-8-sig")
    except UnicodeDecodeError:
        _raise(_invalid("SCHEMA_VIOLATION", "文件必须使用 UTF-8 编码", info.filename))
    if "\x00" in text or any(0xD800 <= ord(ch) <= 0xDFFF for ch in text):
        _raise(_invalid("SCHEMA_VIOLATION", "文件内容包含 NUL 或无效 Unicode 字符", info.filename))
    return text


def _read_import_package(
    zf: zipfile.ZipFile,
    entries: dict[str, zipfile.ZipInfo],
    extract_dir: Path,
    limits: PackageLimits,
    counters: dict[str, int],
) -> tuple[ProblemPackageConfig, str, list[SampleInput], bytes, list[tuple[str, bytes]], set[str]]:
    cases: set[str] = set()
    file_samples: set[str] = set()
    attachment_entries = []
    for name, entry in entries.items():
        if entry.orig_filename != name:
            _raise(_invalid("PATH_INVALID", "ZIP 条目名包含 NUL 或不规范分隔符", name))
        if name in ("tests/", _SAMPLE_ROOT, _ATTACHMENT_ROOT) and entry.is_dir():
            if stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFDIR):
                _raise(_invalid("FILE_TYPE_INVALID", "必须是普通目录", name))
            continue
        if entry.flag_bits & 1 or entry.compress_type not in (
            zipfile.ZIP_STORED,
            zipfile.ZIP_DEFLATED,
        ):
            _raise(_invalid("FILE_TYPE_INVALID", "仅支持普通未加密的 ZIP 条目", name))
        if name in _IMPORT_DOCUMENTS or name in _IMPORT_DOCS_OPTIONAL:
            continue
        if name.startswith(_ATTACHMENT_ROOT):
            filename = name.removeprefix(_ATTACHMENT_ROOT)
            _check_regular_entry(entry, name)
            try:
                file_extension(filename)
            except AppError as exc:
                _raise(_invalid("ATTACHMENT_INVALID", exc.message, name))
            if entry.file_size > ATTACHMENT_FILE_BYTES:
                _raise(
                    _invalid(
                        "ATTACHMENT_INVALID", f"附件为 {entry.file_size} 字节，上限为 5 MiB", name
                    )
                )
            attachment_entries.append((filename, entry))
            continue
        if match := _IMPORT_CASE_PATH.fullmatch(name):
            _check_regular_entry(entry, name)
            cases.add(match[1])
            continue
        if sample_match := _IMPORT_SAMPLE_PATH.fullmatch(name):
            _check_regular_entry(entry, name)
            file_samples.add(sample_match[1])
            continue
        _raise(
            _invalid(
                "PATH_INVALID",
                "文件位置或命名不对。请将文件直接放在 ZIP 根目录，"
                "测试点放在 tests/ 下按同名 .in/.out 配对（如 1.in 与 1.out）。",
                name,
            )
        )

    documents: dict[str, str] = {}
    for name in _IMPORT_DOCUMENTS:
        info = entries.get(name)
        if info is None:
            _raise(_invalid("SCHEMA_VIOLATION", "ZIP 根目录缺少必需文件", name))
        _check_regular_entry(info, name)
        documents[name] = _read_zip_text(zf, info, limits, counters)

    statement = documents["statement.md"]
    if not statement.strip():
        _raise(_invalid("SCHEMA_VIOLATION", "题面不能为空白", "statement.md"))
    try:
        values = json.loads(documents["problem.json"], object_pairs_hook=_unique_json_object)
    except json.JSONDecodeError as exc:
        _raise(
            _invalid(
                "SCHEMA_VIOLATION",
                f"第 {exc.lineno} 行、第 {exc.colno} 列附近有 JSON 语法错误，"
                "请检查双引号、逗号和括号。",
                "problem.json",
            )
        )
    except RecursionError:
        _raise(
            _invalid("SCHEMA_VIOLATION", "JSON 嵌套太深，请按示例重新整理配置。", "problem.json")
        )
    except ValueError as exc:
        _raise(_invalid("SCHEMA_VIOLATION", str(exc), "problem.json"))
    if not isinstance(values, dict):
        _raise(
            _invalid(
                "SCHEMA_VIOLATION", "根节点须为 JSON 对象（用花括号包裹字段）。", "problem.json"
            )
        )
    if type(values.get("format_version")) is not int:
        _raise(
            _invalid(
                "SCHEMA_VIOLATION",
                '请填写整数 2，例如 "format_version": 2。',
                "problem.json.format_version",
            )
        )
    if values["format_version"] != 2:
        _raise(
            _invalid(
                "FORMAT_UNSUPPORTED",
                "整题包仅支持 V2（format_version: 2）",
                "problem.json.format_version",
            )
        )
    try:
        config = ProblemPackageConfig.model_validate(values, strict=True, extra="forbid")
    except ValidationError as exc:
        raise PackageError(
            "TEST_SUITE_INVALID",
            "题目配置校验失败",
            422,
            [
                {
                    "code": "SCHEMA_VIOLATION",
                    "path": "problem.json"
                    + "".join(
                        f"[{part}]" if isinstance(part, int) else f".{part}"
                        for part in issue["loc"]
                    ),
                    "message": _config_issue(issue),
                }
                for issue in exc.errors(include_input=False, include_url=False)
            ],
        ) from None

    ordered_cases = sorted(cases, key=_natural_key)
    if not ordered_cases:
        _raise(
            _invalid(
                "CASE_COUNT_ZERO",
                "至少放入一组测试点，例如 tests/1.in 和 tests/1.out。",
                "tests/",
            )
        )
    if len(ordered_cases) > limits.max_cases:
        _raise(
            _invalid(
                "TOO_MANY_CASES",
                f"检测到 {len(ordered_cases)} 个测试点，上限为 {limits.max_cases} 个。",
                "tests/",
            )
        )
    missing = []
    for key in ordered_cases:
        input_path, answer_path = f"tests/{key}.in", f"tests/{key}.out"
        if input_path not in entries or entries[input_path].is_dir():
            missing.append(
                {
                    "code": "CASE_FILE_MISSING",
                    "path": input_path,
                    "message": f"缺少输入文件，请补上与 {answer_path} 配对的文件。",
                }
            )
        if answer_path not in entries or entries[answer_path].is_dir():
            missing.append(
                {
                    "code": "CASE_ANSWER_MISSING",
                    "path": answer_path,
                    "message": f"缺少输出文件，请补上与 {input_path} 配对的文件。",
                }
            )
    if missing:
        _raise(PackageError("TEST_SUITE_INVALID", "测试点文件未配对", 422, missing))

    ordered_file_samples = sorted(file_samples, key=_natural_key)
    missing_samples = []
    for key in ordered_file_samples:
        in_path, out_path = f"samples/{key}.in", f"samples/{key}.out"
        if in_path not in entries or entries[in_path].is_dir():
            missing_samples.append(
                {
                    "code": "SAMPLE_FILE_MISSING",
                    "path": in_path,
                    "message": f"缺少样例输入文件，请补上与 {out_path} 配对的文件。",
                }
            )
        if out_path not in entries or entries[out_path].is_dir():
            missing_samples.append(
                {
                    "code": "SAMPLE_FILE_MISSING",
                    "path": out_path,
                    "message": f"缺少样例输出文件，请补上与 {in_path} 配对的文件。",
                }
            )
    if missing_samples:
        _raise(PackageError("TEST_SUITE_INVALID", "样例文件未配对", 422, missing_samples))

    try:
        layout = parse_statement(statement)
    except ValueError as exc:
        _raise(_invalid("SAMPLE_BLOCK_INVALID", str(exc), "statement.md"))

    file_sample_pool: list[SampleInput] = []
    referenced_sample_keys: set[str] = set()
    case_key_lookup = {key.casefold(): key for key in ordered_cases}
    sample_key_lookup = {key.casefold(): key for key in ordered_file_samples}
    extra_sample_paths: set[str] = set()

    for key in ordered_file_samples:
        in_path, out_path = f"samples/{key}.in", f"samples/{key}.out"
        extra_sample_paths.update((in_path, out_path))

    for item in layout.items:
        if not isinstance(item, SampleDirective):
            continue
        norm_ref = item.ref.casefold()
        if sample_key := sample_key_lookup.get(norm_ref):
            in_path, out_path = f"samples/{sample_key}.in", f"samples/{sample_key}.out"
        elif case_key := case_key_lookup.get(norm_ref):
            in_path, out_path = f"tests/{case_key}.in", f"tests/{case_key}.out"
        else:
            _raise(
                _invalid(
                    "SAMPLE_REF_MISSING",
                    f"第 {item.line} 行：引用的样例 `{item.ref}` 在 samples/ 与 tests/ "
                    "中均不存在（需同时存在 .in 与 .out）",
                    "statement.md",
                )
            )
        referenced_sample_keys.add(norm_ref)
        in_text = _read_zip_text(zf, entries[in_path], limits, counters)
        out_text = _read_zip_text(zf, entries[out_path], limits, counters)
        file_sample_pool.append(
            SampleInput(input=in_text, output=out_text, title=item.title, ref=item.ref)
        )

    try:
        resolved_samples = resolve_statement_samples(statement, file_sample_pool)
    except ValueError as exc:
        _raise(_invalid("SAMPLE_BLOCK_INVALID", str(exc), "statement.md"))

    # 未在正文显式写 ::sample[...] 的 samples/ 独立文件样例，也自动追加到末尾
    for key in ordered_file_samples:
        if key.casefold() in referenced_sample_keys:
            continue
        in_text = _read_zip_text(zf, entries[f"samples/{key}.in"], limits, counters)
        out_text = _read_zip_text(zf, entries[f"samples/{key}.out"], limits, counters)
        resolved_samples.append(SampleInput(input=in_text, output=out_text, ref=key))

    if not resolved_samples:
        _raise(
            _invalid(
                "SAMPLE_BLOCK_INVALID",
                "至少需要一组样例：请在 statement.md 中使用 ```input1 / ```output1 "
                "或 ::sample[1]（引用 tests/ 或 samples/）",
                "statement.md",
            )
        )
    if len(resolved_samples) > _MAX_SAMPLES:
        _raise(
            _invalid(
                "SAMPLE_BLOCK_INVALID",
                f"题面与 samples/ 合计最多包含 {_MAX_SAMPLES} 组样例",
                "statement.md",
            )
        )
    for idx, sample in enumerate(resolved_samples, start=1):
        sample.ordinal = idx

    manifest = {
        "format_version": 1,
        "cases": [
            {"id": key, "input": f"tests/{key}.in", "answer": f"tests/{key}.out"}
            for key in ordered_cases
        ],
    }
    if len(attachment_entries) > ATTACHMENT_COUNT:
        _raise(
            _invalid(
                "ATTACHMENT_INVALID",
                f"检测到 {len(attachment_entries)} 个附件，最多 10 个。",
                _ATTACHMENT_ROOT,
            )
        )
    attachment_bytes = sum(entry.file_size for _, entry in attachment_entries)
    if attachment_bytes > ATTACHMENT_TOTAL_BYTES:
        _raise(
            _invalid(
                "ATTACHMENT_INVALID",
                f"附件合计 {attachment_bytes} 字节，上限为 15 MiB。",
                _ATTACHMENT_ROOT,
            )
        )
    attachments = []
    for filename, entry in attachment_entries:
        target = extract_dir / entry.filename
        _extract_file(zf, entry, target, limits, counters)
        content = target.read_bytes()
        target.unlink()
        try:
            image_type(filename, content)
        except AppError as exc:
            _raise(_invalid("ATTACHMENT_INVALID", exc.message, entry.filename))
        attachments.append((filename, content))
    if attachments:
        (extract_dir / _ATTACHMENT_ROOT).rmdir()
    return (
        config,
        statement,
        resolved_samples,
        json.dumps(manifest, separators=(",", ":")).encode(),
        attachments,
        extra_sample_paths,
    )


def _config_issue(issue: ErrorDetails) -> str:
    context = issue.get("ctx", {})
    match issue["type"]:
        case "missing":
            return "缺少必填字段。"
        case "extra_forbidden":
            return "不支持此字段，请检查拼写或删除。"
        case "literal_error":
            return f"允许的值为 {context['expected']}。"
        case "string_pattern_mismatch":
            if issue["loc"] == ("slug",):
                return (
                    "题目编号须以小写字母或数字开头，只能包含小写字母、数字和连字符，最长 64 字符。"
                )
            return f"格式须符合 {context['pattern']}。"
        case "string_type":
            return "须填写字符串。"
        case "int_type":
            return "须填写整数。"
        case "list_type":
            return "须填写 JSON 数组。"
        case "model_type":
            return "须填写 JSON 对象。"
        case "greater_than_equal":
            return f"不得小于 {context['ge']}。"
        case "too_long":
            return f"有 {context['actual_length']} 项，上限为 {context['max_length']} 项。"
        case "too_short":
            return f"有 {context['actual_length']} 项，至少需要 {context['min_length']} 项。"
        case "string_too_long":
            return f"最长 {context['max_length']} 个字符。"
        case "string_too_short":
            return f"至少填写 {context['min_length']} 个字符。"
        case _:
            return issue["msg"].removeprefix("Value error, ")


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"存在重复字段 {key[:80]!r}，同名字段只能填写一次。")
        if not _valid_json_text(key) or not _valid_json_text(value):
            raise ValueError(f"字段 {key[:80]!r} 包含无效 Unicode 或 NUL 字符。")
        result[key] = value
    return result


def _valid_json_text(value: Any) -> bool:
    if isinstance(value, str):
        return "\x00" not in value and not any(0xD800 <= ord(c) <= 0xDFFF for c in value)
    if isinstance(value, list):
        return all(_valid_json_text(item) for item in value)
    # Object contents are checked by the JSON object's own hook.
    return True


def _check_regular_entry(entry: zipfile.ZipInfo, locator: str) -> None:
    mode = stat.S_IFMT(entry.external_attr >> 16)
    if stat.S_ISLNK(mode):
        _raise(_invalid("SYMLINK_NOT_ALLOWED", "不允许符号链接条目", locator))
    if entry.is_dir() or (mode and not stat.S_ISREG(mode)):
        _raise(_invalid("FILE_TYPE_INVALID", "必须是普通文件", locator))


def validate_package(
    zip_path: Path,
    extract_dir: Path,
    limits: PackageLimits | None = None,
    *,
    import_problem: bool = False,
) -> dict[str, Any]:
    """校验并解压到 extract_dir，返回 outcome 字典。

    outcome = {report, content_hash, manifest, cases, extract_dir}
    失败抛 PackageError（调用方负责清理 extract_dir）。
    """
    limits = limits or PackageLimits.from_settings()

    zip_size = zip_path.stat().st_size
    if zip_size > limits.zip_max_bytes:
        _raise(_too_large(f"ZIP 为 {zip_size} 字节，上限为 {limits.zip_max_bytes} 字节。", "ZIP"))

    try:
        zf = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError):
        _raise(_invalid("SCHEMA_VIOLATION", "无法读取 ZIP，请用 ZIP 格式重新压缩后上传。", "ZIP"))

    with zf:
        infos = zf.infolist()
        regular = [i for i in infos if not i.is_dir()]
        if len(regular) > limits.max_files:
            _raise(
                _invalid(
                    "TOO_MANY_FILES",
                    f"包含 {len(regular)} 个文件，上限为 {limits.max_files} 个。",
                    "ZIP",
                )
            )
        header_total = 0
        for info in regular:
            if info.file_size > limits.file_max_bytes:
                _raise(
                    _too_large(
                        f"解压后为 {info.file_size} 字节，"
                        f"单文件上限为 {limits.file_max_bytes} 字节。",
                        info.filename,
                    )
                )
            header_total += info.file_size
        if header_total > limits.total_max_bytes:
            _raise(
                _too_large(
                    f"解压后共 {header_total} 字节，上限为 {limits.total_max_bytes} 字节。",
                    "ZIP",
                )
            )

        # 跨平台条目冲突/别名先于任何落盘（R5）
        _check_entry_collisions(infos)

        by_name: dict[str, zipfile.ZipInfo] = {i.filename: i for i in infos}

        extract_dir.mkdir(parents=True, exist_ok=True)
        counters = {"total_bytes": 0}
        metadata: dict[str, Any] = {}
        extra_sample_paths: set[str] = set()
        if import_problem:
            config, statement, resolved_samples, manifest_bytes, attachments, extra_sample_paths = (
                _read_import_package(zf, by_name, extract_dir, limits, counters)
            )
            metadata = {
                "problem_config": config,
                "statement_md": statement,
                "samples": resolved_samples,
                "attachments": attachments,
            }
            (extract_dir / "manifest.json").write_bytes(manifest_bytes)
        else:
            manifest_info = by_name.get("manifest.json")
            if manifest_info is None or manifest_info.is_dir():
                _raise(_invalid("MANIFEST_NOT_FOUND", "manifest.json 必须位于 ZIP 根"))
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
            _check_regular_entry(entry, locator)

        # 流式解压被引用文件（真实字节计数、压缩率上限）
        case_rows: list[dict[str, Any]] = []
        file_digests: dict[str, str] = {}
        for normalized, (_idx, _key) in sorted(ref_norm.items(), key=lambda kv: kv[1]):
            info = by_name[normalized]
            dest = extract_dir / normalized
            file_digests[normalized] = _extract_file(zf, info, dest, limits, counters)

        # 落盘完整性：逐文件重算大小/SHA256 与解压流摘要交叉校验（R5）
        file_meta: dict[str, tuple[int, str]] = {}
        for normalized in sorted(file_digests):
            size, sha = _file_meta(extract_dir / normalized)
            if sha != file_digests[normalized]:
                _raise(
                    _invalid(
                        "FILE_CONTENT_MISMATCH",
                        f"落盘文件摘要与解压流不一致：{normalized}",
                        f"zip:{normalized}",
                    )
                )
            file_meta[normalized] = (size, sha)

        for idx, case in enumerate(cases):
            in_norm = _normalize_ref(case["input"], f"cases[{idx}].input")
            ans_norm = _normalize_ref(case["answer"], f"cases[{idx}].answer")
            case_rows.append(
                {
                    "case_key": case["id"],
                    "ordinal": idx + 1,
                    "input_key": in_norm,
                    "answer_key": ans_norm,
                    "input_bytes": file_meta[in_norm][0],
                    "answer_bytes": file_meta[ans_norm][0],
                    "input_sha256": file_meta[in_norm][1],
                    "answer_sha256": file_meta[ans_norm][1],
                }
            )

        # 未引用文件告警（§13.1）
        warnings: list[dict[str, str]] = []
        referenced = set(ref_norm)
        if import_problem:
            referenced.update((*_IMPORT_DOCUMENTS, *_IMPORT_DOCS_OPTIONAL))
            referenced.update(_ATTACHMENT_ROOT + filename for filename, _ in attachments)
            referenced.update(extra_sample_paths)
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
            "total_bytes": len(manifest_bytes) + sum(size for size, _ in file_meta.values()),
            "content_hash": content_hash,
            "manifest": {"format_version": manifest["format_version"]},
            "errors": [],
            "warnings": warnings,
        }
        return {
            **metadata,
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
    try:
        with zf.open(info) as src, dest.open("wb") as dst:
            while chunk := src.read(_CHUNK):
                file_bytes += len(chunk)
                counters["total_bytes"] += len(chunk)
                if file_bytes > limits.file_max_bytes:
                    _raise(
                        _too_large(
                            f"单文件解压大小超过 {limits.file_max_bytes} 字节。", info.filename
                        )
                    )
                if counters["total_bytes"] > limits.total_max_bytes:
                    _raise(
                        _too_large(f"解压总量超过 {limits.total_max_bytes} 字节。", info.filename)
                    )
                if file_bytes > limits.ratio_floor_bytes:
                    ratio = file_bytes / max(1, info.compress_size)
                    if ratio > limits.ratio_max:
                        _raise(
                            _too_large(
                                f"解压体积已达压缩后体积的 {ratio:g} 倍，"
                                f"上限为 {limits.ratio_max} 倍。",
                                info.filename,
                            )
                        )
                digest.update(chunk)
                dst.write(chunk)
    except (zipfile.BadZipFile, EOFError, RuntimeError, ZlibError) as exc:
        raise _invalid(
            "SCHEMA_VIOLATION", "此文件无法解压，请检查源文件并重新打包。", info.filename
        ) from exc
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
