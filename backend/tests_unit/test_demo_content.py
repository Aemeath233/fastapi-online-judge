"""演示题内容回归（本机试用 R4）：无占位图、无重复段标题、数据包可生成。"""

from __future__ import annotations

import io
import json
import zipfile

from app.cli import DEMO_MANIFEST, DEMO_STATEMENT, build_demo_zip


def test_demo_statement_has_no_placeholder_or_duplicate_heading() -> None:
    assert "static.example.com" not in DEMO_STATEMENT
    assert "![" not in DEMO_STATEMENT
    assert not DEMO_STATEMENT.lstrip().startswith("#")
    assert "A+B" in DEMO_STATEMENT


def test_demo_zip_contains_manifest_and_cases() -> None:
    payload = build_demo_zip()
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = set(archive.namelist())
        assert "manifest.json" in names
        assert "tests/001.in" in names and "tests/001.out" in names
        assert json.loads(archive.read("manifest.json"))["format_version"] == 1
        assert DEMO_MANIFEST["cases"][0]["id"] == "001"
