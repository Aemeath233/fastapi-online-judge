"""manifest format_version=1 的 JSON Schema（API_CONTRACT §13.2 原文内嵌）。"""

from __future__ import annotations

from typing import Any

MANIFEST_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://fastapi-oj.local/schemas/test-package-manifest-v1.json",
    "title": "OJ 测试数据包 manifest",
    "type": "object",
    "additionalProperties": False,
    "required": ["format_version", "cases"],
    "properties": {
        "format_version": {"const": 1},
        "name": {"type": "string", "minLength": 1, "maxLength": 100},
        "cases": {
            "type": "array",
            "minItems": 1,
            "maxItems": 500,
            "items": {"$ref": "#/$defs/case"},
        },
    },
    "$defs": {
        "case": {
            "type": "object",
            "additionalProperties": False,
            "required": ["id", "input", "answer"],
            "properties": {
                "id": {"type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$"},
                "input": {
                    "type": "string",
                    "pattern": "^tests/(?:[A-Za-z0-9][A-Za-z0-9_.-]*/)*[A-Za-z0-9][A-Za-z0-9_.-]*$",
                },
                "answer": {
                    "type": "string",
                    "pattern": "^tests/(?:[A-Za-z0-9][A-Za-z0-9_.-]*/)*[A-Za-z0-9][A-Za-z0-9_.-]*$",
                },
            },
        }
    },
}
