import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from app.services.statement_layout import embedded_samples, sample_marker_error
from app.services.test_package import PackageError, validate_package

FIRST = "~~~oj-sample-input\n\n~~~\n\n~~~oj-sample-output\n10\n\n~~~"
SECOND = "~~~oj-sample-input\n  1 2\n~~~\n\n~~~oj-sample-output\n3\n~~~"


@pytest.mark.parametrize(
    "source",
    [
        "[[samples]]\n\n[[samples]]",
        "> [[samples]]",
        "- [[samples]]",
        "正文 [[samples]]",
        "[[samples]]\n相邻段落",
        "| 标题 |\n| --- |\n| [[samples]] |",
        "<div>[[samples]]</div>",
    ],
)
def test_invalid_marker(source: str):
    assert sample_marker_error(source) is not None


def test_marker_in_code_is_literal():
    assert (
        sample_marker_error("正文\n\n[[samples]]\n\n`[[samples]]`\n\n~~~\n[[samples]]\n~~~") is None
    )


def test_embedded_samples_preserve_content_in_document_order():
    source = f"开头\n\n{FIRST}\n\n~~~oj-sample-note\n公式 $x$\n~~~\n\n中间段落\n\n{SECOND}"
    samples = embedded_samples(source)
    assert [(s.input, s.output, s.explanation) for s in samples] == [
        ("", "10\n", "公式 $x$"),
        ("  1 2", "3", None),
    ]
    assert embedded_samples(source.replace("\n", "\r\n")) == samples
    literal = "~~~~text\n~~~oj-sample-input\nignored\n~~~\n~~~~"
    assert embedded_samples(literal) == []
    encoded = json.dumps({"input": "1\r\n", "output": ""})
    assert embedded_samples(f"~~~oj-sample-json\n{encoded}\n~~~")[0].input == "1\r\n"


@pytest.mark.parametrize(
    "source",
    [
        "~~~oj-sample-input\n1",
        "~~~oj-sample-output\n1\n~~~",
        "\n".join(f"> {line}" for line in FIRST.splitlines()),
        f"{FIRST}\n\n[[samples]]",
        f"{FIRST}\n\n" * 21,
    ],
)
def test_rejects_invalid_sample_layout(source):
    with pytest.raises(ValueError, match="样例"):
        embedded_samples(source)


def test_zip_samples_from_statement(tmp_path):
    example = (
        Path(__file__).resolve().parents[2] / "frontend/public/examples/problem-package-v1.zip"
    )
    archive = tmp_path / "problem.zip"
    with ZipFile(example) as source:
        config = json.loads(source.read("problem.json"))
        cases = {name: source.read(name) for name in source.namelist() if name.startswith("tests/")}
    assert "samples" not in config
    shipped = validate_package(example, tmp_path / "download", import_problem=True)
    assert [(item.input, item.output) for item in shipped["problem_config"].samples] == [
        ("2 3\n", "5\n"),
        ("-1000000000 1000000000\n", "0\n"),
    ]
    assert shipped["report"]["case_count"] == 2

    def write_zip():
        with ZipFile(archive, "w") as target:
            target.writestr("problem.json", json.dumps(config))
            target.writestr("statement.md", f"题面\n\n{FIRST}\n\n提示\n\n{SECOND}")
            for name, data in cases.items():
                target.writestr(name, data)

    config["samples"] = [{"input": "1 2", "output": "3"}]
    write_zip()
    with pytest.raises(PackageError) as rejected:
        validate_package(archive, tmp_path / "ambiguous", import_problem=True)
    assert rejected.value.errors == [
        {
            "code": "SAMPLE_BLOCK_INVALID",
            "message": "样例仅填写一处",
            "path": "problem.json.samples",
        }
    ]
    config.pop("samples")
    write_zip()
    outcome = validate_package(archive, tmp_path / "valid", import_problem=True)
    assert [(item.input, item.output) for item in outcome["problem_config"].samples] == [
        ("", "10\n"),
        ("  1 2", "3"),
    ]


def test_zip_readme_matches_the_guide_and_is_excluded_from_test_data(tmp_path):
    root = Path(__file__).resolve().parents[2]
    example = root / "frontend/public/examples/problem-package-v1.zip"
    without_readme = tmp_path / "no-guide.zip"
    with ZipFile(example) as source, ZipFile(without_readme, "w") as target:
        expected = (root / "docs/PROBLEM_PACKAGE.md").read_text(encoding="utf-8")
        assert source.read("README.md").decode("utf-8") == expected
        assert "155000" in expected
        for name in source.namelist():
            if name != "README.md":
                target.writestr(name, source.read(name))
    original = validate_package(example, tmp_path / "original", import_problem=True)
    stripped = validate_package(without_readme, tmp_path / "stripped", import_problem=True)
    assert original["content_hash"] == stripped["content_hash"]
    assert original["report"]["warnings"] == []
    assert not (tmp_path / "original/README.md").exists()
    assert [name for name, _ in original["attachments"]] == ["note.txt"]
    assert not (tmp_path / "original/attachments").exists()


@pytest.mark.parametrize(
    ("config_override", "skipped", "locations"),
    [
        ('{\n  "format_version": 1,\n}', set(), ["problem.json"]),
        (
            '{"format_version": 1, "slug": "Bad", "title": 5}',
            set(),
            ["problem.json.title", "problem.json.slug"],
        ),
        (None, {"tests/001.out", "tests/002.in"}, ["tests/001.out", "tests/002.in"]),
    ],
)
def test_import_diagnostics_point_to_source_files_and_fields(
    tmp_path, config_override, skipped, locations
):
    example = (
        Path(__file__).resolve().parents[2] / "frontend/public/examples/problem-package-v1.zip"
    )
    archive = tmp_path / "invalid.zip"
    with ZipFile(example) as source, ZipFile(archive, "w") as target:
        for name in source.namelist():
            if name not in skipped:
                content = (
                    config_override
                    if name == "problem.json" and config_override
                    else source.read(name)
                )
                target.writestr(name, content)
    with pytest.raises(PackageError) as rejected:
        validate_package(archive, tmp_path / "unpacked", import_problem=True)
    errors = rejected.value.errors
    assert [issue["path"] for issue in errors] == locations
    if locations == ["problem.json"]:
        assert "第 3 行、第 1 列" in errors[0]["message"]
