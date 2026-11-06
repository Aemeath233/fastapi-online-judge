"""题面 Markdown 写入清洗（API_CONTRACT §4.1「服务端清洗」，A2）。

两层防护：bleach 清洗原始 HTML 标签与危险属性/协议；正则中和 markdown 链接
目标中的危险协议（bleach 不解析 markdown 源，`[x](javascript:...)` 是纯文本）。
渲染层另有前端 DOMPurify 兜底。
"""

from __future__ import annotations

import re

import bleach

ALLOWED_TAGS = [
    "p",
    "br",
    "hr",
    "strong",
    "em",
    "del",
    "code",
    "pre",
    "blockquote",
    "ul",
    "ol",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "a",
    "img",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
]
ALLOWED_ATTRIBUTES = {"a": ["href", "title"], "img": ["src", "alt", "title"]}
ALLOWED_PROTOCOLS = ["http", "https", "mailto"]

#: markdown 链接/图片目标中的危险协议（允许 `](` 间空白，大小写不敏感）
_UNSAFE_LINK = re.compile(r"\]\(\s*(?:javascript|vbscript|data)\s*:", re.IGNORECASE)


def clean_markdown(text: str) -> str:
    """清洗单个 Markdown 字段：移除危险 HTML，中和危险链接目标。"""
    cleaned = bleach.clean(
        text,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        protocols=ALLOWED_PROTOCOLS,
        strip=True,
    )
    return _UNSAFE_LINK.sub("](#", cleaned)
