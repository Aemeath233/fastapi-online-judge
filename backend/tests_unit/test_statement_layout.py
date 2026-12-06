import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from app.schemas.problem import SampleInput
from app.services.problem_service import _dump_samples
from app.services.statement_layout import (
    InlineSample,
    SampleDirective,
    parse_statement,
    resolve_statement_samples,
)
from app.services.test_package import PackageError, _natural_key, validate_package

FIRST = "~~~input1 第一组\n\n~~~\n\n~~~output1\n10\n\n~~~"
SECOND = "```input2 第二组\n  1 2\n```\n\n```output2\n3\n```"


@pytest.mark.parametrize(
    "source",
    [
        "> ::sample[1]",
        "- ::sample[1]",
        "正文 ::sample[1]",
        "| 标题 |\n| --- |\n| ::sample[1] |",
        "::sample[1] 尾巴",
        "::sample[1]\n::sample[1]",
        "::sample[bad!name]",
        "::sample[]",
        "~~~input1\n1\n~~~\n\n~~~input1\n2\n~~~\n\n~~~output1\n3\n~~~",
        "~~~input1\n1\n~~~",
        "~~~output1\n1\n~~~",
        "~~~input21\n1\n~~~\n\n~~~output21\n1\n~~~",
        "> ~~~input1\n> 1\n> ~~~\n\n> ~~~output1\n> 2\n> ~~~",
        "~~~input1\n~~~output1\n1\n~~~",
    ],
)
def test_invalid_statement_syntax_is_rejected(source: str):
    with pytest.raises(ValueError):
        parse_statement(source)


def test_parse_statement_supports_inline_hydro_fences_and_ref_directives():
    source = (
        f"开头\n\n{FIRST}\n\n::sample[edge_large 大数据边界]\n\n中间段落\n\n"
        "`::sample[ignored]`\n\n"
        "~~~~text\n~~~input1\nignored\n~~~\n::sample[ignored]\n~~~~\n\n"
        f"{SECOND}"
    )
    layout = parse_statement(source)
    assert len(layout.inline_samples) == 2
    assert layout.inline_samples[0].id == 1
    assert layout.inline_samples[0].title == "第一组"
    assert layout.inline_samples[0].input == ""
    assert layout.inline_samples[0].output == "10\n"
    assert layout.inline_samples[1].id == 2
    assert layout.inline_samples[1].title == "第二组"
    assert layout.inline_samples[1].input == "  1 2"
    assert layout.inline_samples[1].output == "3"
    assert len(layout.directives) == 1
    assert layout.directives[0].ref == "edge_large"
    assert layout.directives[0].title == "大数据边界"
    assert [type(item) for item in layout.items] == [
        InlineSample,
        SampleDirective,
        InlineSample,
    ]


def test_resolve_statement_samples_merges_stored_refs_and_inline_fences():
    statement = "说明\n\n::sample[1 基础]\n\n```input2 手工\n4 5\n```\n\n```output2\n9\n```"
    existing = [
        SampleInput(input="2 3\n", output="5\n", title="旧标题", ref="1", ordinal=1),
    ]
    resolved = resolve_statement_samples(statement, existing)
    assert [item.model_dump() for item in resolved] == [
        {
            "ordinal": 1,
            "ref": "1",
            "title": "基础",
            "input": "2 3\n",
            "output": "5\n",
            "explanation": None,
        },
        {
            "ordinal": 2,
            "ref": None,
            "title": "手工",
            "input": "4 5",
            "output": "9",
            "explanation": None,
        },
    ]

    with pytest.raises(ValueError):
        resolve_statement_samples("说明\n\n::sample[missing]", existing)


def test_dump_samples_preserves_title_and_ref():
    dumped = _dump_samples(
        [SampleInput(input="1\n", output="2\n", title="示例一", ref="1", explanation="note")]
    )
    assert dumped == [
        {
            "ordinal": 1,
            "input": "1\n",
            "output": "2\n",
            "title": "示例一",
            "ref": "1",
            "explanation": "note",
        }
    ]


def test_natural_key_sorts_mixed_test_names_sanely():
    names = ["10", "2", "1", "edge_10", "edge_2", "alpha"]
    assert sorted(names, key=_natural_key) == ["1", "2", "10", "alpha", "edge_2", "edge_10"]


def test_example_problem_package_v2_matches_spec_and_ai_guide(tmp_path: Path):
    root = Path(__file__).resolve().parents[2]
    example = root / "frontend/public/examples/problem-package-v2.zip"
    doc = (root / "docs/PROBLEM_PACKAGE.md").read_bytes()
    with ZipFile(example) as archive:
        names = set(archive.namelist())
        assert "AI_GUIDE.md" in names
        assert archive.read("AI_GUIDE.md").replace(b"\r\n", b"\n") == doc.replace(b"\r\n", b"\n")
        config = json.loads(archive.read("problem.json"))
        assert config["format_version"] == 2
        assert "tests/1.in" in names and "tests/edge_large.in" in names

    outcome = validate_package(example, tmp_path / "extract", import_problem=True)
    assert outcome["report"]["case_count"] == 3
    assert outcome["report"]["file_count"] == 6
    assert outcome["report"]["warnings"] == []
    assert [case["id"] for case in outcome["manifest"]["cases"]] == ["1", "2", "edge_large"]
    assert [sample.ref for sample in outcome["samples"]] == ["1", "2"]
    assert [sample.title for sample in outcome["samples"]] == ["基础示例", "负数边界"]
    assert outcome["samples"][0].input == "2 3\n"
    assert outcome["samples"][0].output == "5\n"


def test_problem_zip_supports_samples_folder_and_flexible_test_names(tmp_path: Path):
    buf = tmp_path / "pkg.zip"
    statement = (
        "给定实数。\n\n::sample[sample_a 样例 A]\n\n"
        "```input2 手工\n1.5\n```\n\n```output2\n3.0\n```"
    )
    with ZipFile(buf, "w") as zf:
        zf.writestr(
            "problem.json",
            json.dumps(
                {
                    "format_version": 2,
                    "slug": "float-test",
                    "title": "浮点精度",
                    "difficulty": "medium",
                    "checker": "float",
                }
            ),
        )
        zf.writestr("statement.md", statement)
        zf.writestr("samples/sample_a.in", "0.5\n")
        zf.writestr("samples/sample_a.out", "1.0\n")
        zf.writestr("tests/tiny_1.in", "1.0\n")
        zf.writestr("tests/tiny_1.out", "2.0\n")
        zf.writestr("tests/tiny_10.in", "10.0\n")
        zf.writestr("tests/tiny_10.out", "20.0\n")
        zf.writestr("tests/tiny_2.in", "2.0\n")
        zf.writestr("tests/tiny_2.out", "4.0\n")
    outcome = validate_package(buf, tmp_path / "extract", import_problem=True)
    assert outcome["problem_config"].checker == "float"
    assert [case["id"] for case in outcome["manifest"]["cases"]] == [
        "tiny_1",
        "tiny_2",
        "tiny_10",
    ]
    assert [s.ref for s in outcome["samples"]] == ["sample_a", None]
    assert [s.title for s in outcome["samples"]] == ["样例 A", "手工"]


def test_problem_zip_rejects_bad_json_keys_or_missing_ref(tmp_path: Path):
    buf = tmp_path / "bad.zip"
    bad_cfg = '{"format_version": 2, "slug": "x", "title": "t", "allowed_languages": ["cpp17"]}'
    with ZipFile(buf, "w") as zf:
        zf.writestr("problem.json", bad_cfg)
        zf.writestr("statement.md", "::sample[nonexistent]")
        zf.writestr("tests/1.in", "1\n")
        zf.writestr("tests/1.out", "1\n")
    with pytest.raises(PackageError) as exc:
        validate_package(buf, tmp_path / "extract", import_problem=True)
    assert exc.value.errors[0]["code"] == "SCHEMA_VIOLATION"
