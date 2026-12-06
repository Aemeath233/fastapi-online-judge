"""Read sample blocks with the same Markdown fences used to render the statement."""

import json
import re

from markdown_it import MarkdownIt
from markdown_it.token import Token

from app.schemas.problem import SampleInput

_MARKER = "[[samples]]"
_PARSER = MarkdownIt("commonmark").enable("table")
_PREFIX = "oj-sample-"
_KINDS = {"input", "output", "note", "json"}
_MAX_SAMPLES = 20


def sample_marker_error(source: str) -> str | None:
    if _MARKER not in source:
        return None
    markers = 0
    tokens = _PARSER.parse(source)
    for index, token in enumerate(tokens):
        if token.type == "html_block" and _MARKER in token.content:
            return "样例标记必须放在正文的独立段落中"
        if token.type != "inline" or _MARKER not in token.content:
            continue
        if not any(
            child.type == "text" and _MARKER in child.content for child in token.children or ()
        ):
            continue
        parent = tokens[index - 1]
        if parent.type != "paragraph_open" or parent.level != 0 or token.content != _MARKER:
            return "样例标记必须放在正文的独立段落中"
        markers += 1
        if markers > 1:
            return "题面只能包含一个样例标记"
    return None


def _fence_kind(token: Token) -> str:
    if token.type != "fence":
        return ""
    info = token.info.strip()
    kind = info.split(maxsplit=1)[0].removeprefix(_PREFIX) if info.startswith(_PREFIX) else ""
    return kind if kind in _KINDS else ""


def _fence_body(token: Token, kind: str, lines: list[str]) -> str:
    assert token.map is not None
    start, end = token.map
    if token.level != 0 or token.info.strip() != _PREFIX + kind:
        raise ValueError(f"第 {start + 1} 行：样例需使用独立的围栏代码块")
    closer = rf" {{0,3}}{re.escape(token.markup)}{re.escape(token.markup[0])}*[ \t]*"
    if end - start < 2 or re.fullmatch(closer, lines[end - 1]) is None:
        raise ValueError(f"第 {start + 1} 行：样例代码块缺少结束围栏")
    return token.content.removesuffix("\n")


def embedded_samples(source: str) -> list[SampleInput]:
    """Extract complete sample groups in document order. Legacy markers carry no data."""
    if _PREFIX not in source:
        return []
    if "\x00" in source:
        raise ValueError("样例题面不可包含 NUL 字符")
    lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    tokens = _PARSER.parse(source)
    samples: list[SampleInput] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        kind = _fence_kind(token)
        if not kind:
            continue
        text = _fence_body(token, kind, lines)
        assert token.map is not None
        location = f"第 {token.map[0] + 1} 行"
        if kind == "json":
            try:
                sample = SampleInput.model_validate(json.loads(text), strict=True, extra="forbid")
            except (ValueError, RecursionError):
                raise ValueError(
                    f"{location}：样例 JSON 需要字符串 input、output 和可选 explanation"
                ) from None
        elif kind == "input":
            if index >= len(tokens) or _fence_kind(tokens[index]) != "output":
                raise ValueError(f"{location}：样例输入块后须紧跟 oj-sample-output 输出块")
            output = _fence_body(tokens[index], "output", lines)
            index += 1
            note = None
            if index < len(tokens) and _fence_kind(tokens[index]) == "note":
                note = _fence_body(tokens[index], "note", lines)
                index += 1
            sample = SampleInput(input=text, output=output, explanation=note)
        else:
            raise ValueError(f"{location}：样例输出或说明须放在同组输入之后")
        for value in (sample.input, sample.output, sample.explanation or ""):
            if "\x00" in value or any("\ud800" <= char <= "\udfff" for char in value):
                raise ValueError("样例不可包含 NUL 或无效 Unicode 字符")
        samples.append(sample)
        if len(samples) > _MAX_SAMPLES:
            raise ValueError("题面最多包含 20 组样例")
    if (
        samples
        and _MARKER in source
        and any(token.type == "inline" and token.content == _MARKER for token in tokens)
    ):
        raise ValueError("题面样例不可与 [[samples]] 标记同时使用")
    return samples
