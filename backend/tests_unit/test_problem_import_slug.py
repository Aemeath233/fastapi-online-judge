from itertools import islice

import pytest

from app.schemas.problem import CreateProblemRequest
from app.services.problem_service import import_slug_candidates


@pytest.mark.parametrize(
    ("slug", "expected"),
    [
        ("ssoier-3011", ["ssoier-3012", "ssoier-3013"]),
        ("a0099", ["a0100", "a0101"]),
        ("3010", ["3011", "3012"]),
        ("sum-demo", ["sum-demo-2", "sum-demo-3"]),
        ("a" * 64, ["a" * 62 + "-2", "a" * 62 + "-3"]),
        ("a" * 63 + "9", ["a" * 62 + "10", "a" * 62 + "11"]),
        ("9" * 64, ["9" * 62 + "-2", "9" * 62 + "-3"]),
    ],
)
def test_import_slug_candidates_in_order(slug, expected):
    candidates = list(islice(import_slug_candidates(slug), len(expected)))
    assert candidates == expected
    for candidate in candidates:
        assert CreateProblemRequest(slug=candidate, title="题目").slug == candidate
