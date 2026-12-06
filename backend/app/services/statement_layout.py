"""V2 自由题面解析器：Hydro 编号围栏（inputN/outputN）与文件样例引用（::sample[key 标题]）。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from markdown_it import MarkdownIt
from markdown_it.token import Token

from app.schemas.problem import SampleInput

_PARSER = MarkdownIt("commonmark").enable("table")
_FENCE_RE = re.compile(r"^(input|output)([1-9][0-9]*)(?:\s+(.*))?$")
_DIRECTIVE_SCAN_RE = re.compile(r"::sample\[")
_DIRECTIVE_RE = re.compile(r"^::sample\[([A-Za-z0-9][A-Za-z0-9_.-]{0,63})(?:\s+(.*?))?\]$")
_MAX_SAMPLES = 20
_MAX_TITLE_LEN = 80


@dataclass(frozen=True)
class InlineSample:
    id: int
    input: str
    output: str
    title: str | None = None
    line: int = 1


@dataclass(frozen=True)
class SampleDirective:
    ref: str
    title: str | None = None
    line: int = 1


@dataclass(frozen=True)
class StatementLayout:
    """题面内按文档出现顺序提取的所有样例项。"""

    items: tuple[InlineSample | SampleDirective, ...]

    @property
    def inline_samples(self) -> list[InlineSample]:
        return [item for item in self.items if isinstance(item, InlineSample)]

    @property
    def directives(self) -> list[SampleDirective]:
        return [item for item in self.items if isinstance(item, SampleDirective)]


def _check_unicode_text(value: str) -> None:
    if "\x00" in value or any("\ud800" <= ch <= "\udfff" for ch in value):
        raise ValueError("样例不可包含 NUL 或无效 Unicode 字符")


def _clean_title(raw: str | None, line: int) -> str | None:
    if raw is None:
        return None
    title = raw.strip()
    if not title:
        return None
    if len(title) > _MAX_TITLE_LEN:
        raise ValueError(f"第 {line} 行：样例标题最长 {_MAX_TITLE_LEN} 字符")
    _check_unicode_text(title)
    return title


def _fence_body(token: Token, lines: list[str]) -> str:
    assert token.map is not None
    start, end = token.map
    closer = rf" {{0,3}}{re.escape(token.markup)}{re.escape(token.markup[0])}*[ \t]*"
    if end - start < 2 or re.fullmatch(closer, lines[end - 1]) is None:
        raise ValueError(f"第 {start + 1} 行：样例代码块缺少结束围栏")
    text = token.content.removesuffix("\n")
    _check_unicode_text(text)
    return text


def parse_statement(source: str) -> StatementLayout:
    """解析题面 Markdown 中的内联样例与文件引用指令。"""
    if "\x00" in source:
        raise ValueError("题面不可包含 NUL 字符")

    lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    tokens = _PARSER.parse(source)

    inputs: dict[int, tuple[str, str | None, int]] = {}
    outputs: dict[int, tuple[str, str | None, int]] = {}
    order: list[tuple[str, int | SampleDirective]] = []
    seen_inline_ids: set[int] = set()
    seen_refs: set[str] = set()

    for index, token in enumerate(tokens):
        if token.type == "fence":
            info = token.info.strip()
            match = _FENCE_RE.fullmatch(info)
            if not match:
                continue
            line = (token.map[0] + 1) if token.map else 1
            if token.level != 0:
                raise ValueError(f"第 {line} 行：样例代码块需写在顶层，不能嵌套在引用或列表中")
            kind, num_text, raw_title = match.groups()
            num = int(num_text)
            if num > _MAX_SAMPLES:
                raise ValueError(f"第 {line} 行：样例编号不可超过 {_MAX_SAMPLES}")
            title = _clean_title(raw_title, line)
            body = _fence_body(token, lines)
            if kind == "input":
                if num in inputs:
                    raise ValueError(f"第 {line} 行：存在重复的 input{num} 样例块")
                inputs[num] = (body, title, line)
            else:
                if num in outputs:
                    raise ValueError(f"第 {line} 行：存在重复的 output{num} 样例块")
                outputs[num] = (body, title, line)
            if num not in seen_inline_ids:
                seen_inline_ids.add(num)
                order.append(("inline", num))
            continue

        if token.type == "html_block" and _DIRECTIVE_SCAN_RE.search(token.content):
            line = (token.map[0] + 1) if token.map else 1
            raise ValueError(f"第 {line} 行：样例引用指令必须放在独立 Markdown 段落中")

        if token.type != "inline" or not _DIRECTIVE_SCAN_RE.search(token.content):
            continue
        if not any(
            child.type == "text" and _DIRECTIVE_SCAN_RE.search(child.content)
            for child in token.children or ()
        ):
            continue

        parent = tokens[index - 1]
        line = (parent.map[0] + 1) if parent.map else 1
        if parent.type != "paragraph_open" or parent.level != 0:
            raise ValueError(f"第 {line} 行：样例引用指令 ::sample[...] 必须写在顶层独立段落中")
        text = token.content.strip()
        dir_match = _DIRECTIVE_RE.fullmatch(text)
        if not dir_match:
            raise ValueError(
                f"第 {line} 行：样例引用语法应为 ::sample[编号] 或 ::sample[编号 标题]"
            )
        ref, raw_title = dir_match.groups()
        norm_ref = ref.casefold()
        if norm_ref in seen_refs:
            raise ValueError(f"第 {line} 行：样例引用 {ref} 重复")
        seen_refs.add(norm_ref)
        title = _clean_title(raw_title, line)
        order.append(("directive", SampleDirective(ref=ref, title=title, line=line)))

    for num, (_, _, line) in inputs.items():
        if num not in outputs:
            raise ValueError(f"第 {line} 行：input{num} 缺少对应的 output{num} 输出块")
    for num, (_, _, line) in outputs.items():
        if num not in inputs:
            raise ValueError(f"第 {line} 行：output{num} 缺少对应的 input{num} 输入块")

    items: list[InlineSample | SampleDirective] = []
    for kind, payload in order:
        if kind == "inline":
            assert isinstance(payload, int)
            in_body, in_title, line = inputs[payload]
            out_body, out_title, _ = outputs[payload]
            items.append(
                InlineSample(
                    id=payload,
                    input=in_body,
                    output=out_body,
                    title=in_title or out_title,
                    line=line,
                )
            )
        else:
            assert isinstance(payload, SampleDirective)
            items.append(payload)

    if len(items) > _MAX_SAMPLES:
        raise ValueError(f"题面最多包含 {_MAX_SAMPLES} 组样例")

    return StatementLayout(items=tuple(items))


def resolve_statement_samples(
    source: str, existing_samples: list[SampleInput] | None = None
) -> list[SampleInput]:
    """根据题面 AST 解析全部样例，结合已保存的文件样例完成引用解析。"""
    layout = parse_statement(source)
    if not layout.items:
        return []

    by_ref: dict[str, SampleInput] = {}
    by_ordinal: dict[str, SampleInput] = {}
    for sample in existing_samples or []:
        if sample.ref:
            by_ref[sample.ref.casefold()] = sample
        elif sample.ordinal is not None:
            by_ordinal[str(sample.ordinal)] = sample

    resolved: list[SampleInput] = []
    for item in layout.items:
        if isinstance(item, InlineSample):
            resolved.append(
                SampleInput(
                    input=item.input,
                    output=item.output,
                    title=item.title,
                    ref=None,
                    explanation=None,
                )
            )
        else:
            found = by_ref.get(item.ref.casefold())
            if found is None and item.ref.isdigit():
                found = by_ordinal.get(item.ref)
            if found is None:
                raise ValueError(f"第 {item.line} 行：题面引用的样例 `{item.ref}` 不存在")
            resolved.append(
                SampleInput(
                    input=found.input,
                    output=found.output,
                    title=item.title if item.title is not None else found.title,
                    ref=item.ref,
                    explanation=found.explanation,
                )
            )

    for index, sample in enumerate(resolved, start=1):
        sample.ordinal = index
    return resolved


__all__ = [
    "InlineSample",
    "SampleDirective",
    "StatementLayout",
    "parse_statement",
    "resolve_statement_samples",
]
