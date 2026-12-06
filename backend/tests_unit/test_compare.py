from app.judge.compare import compare_exact, compare_float, compare_tokens, verdict_for


def test_compare_tokens_ignores_trailing_and_redundant_whitespace():
    assert compare_tokens(b"1  2\n3 \r\n", b"1 2 3\n") is True
    assert compare_tokens(b"1 2", b"1 3") is False


def test_compare_exact_preserves_whitespace_and_newlines():
    assert compare_exact(b"1 2\n", b"1 2\n") is True
    assert compare_exact(b"1 2\r\n", b"1 2\n") is False
    assert compare_exact(b"1  2\n", b"1 2\n") is False


def test_compare_float_supports_absolute_and_relative_tolerance():
    assert compare_float(b"3.1415926", b"3.1415927") is True
    assert compare_float(b"1.0000009", b"1.0") is True
    assert compare_float(b"1.000002", b"1.0") is False
    # Relative tolerance for large magnitudes: 1e9 * 1e-6 = 1e3
    assert compare_float(b"1000000500.0", b"1000000000.0") is True
    assert compare_float(b"1000002000.0", b"1000000000.0") is False
    # Non-finite floats never match numeric answers; text fallback requires exact match
    assert compare_float(b"nan", b"1.0") is False
    assert compare_float(b"inf", b"1.0") is False
    assert compare_float(b"inf", b"inf") is True
    # Non-numeric tokens still require exact match
    assert compare_float(b"YES 1.0", b"YES 1.0000001") is True
    assert compare_float(b"NO 1.0", b"YES 1.0") is False
    assert compare_float(b"1.0 2.0", b"1.0") is False


def test_verdict_for_dispatches_checker_modes():
    assert verdict_for(b"a\n", b"a\n", "exact") == "AC"
    assert verdict_for(b"a \n", b"a\n", "exact") == "WA"
    assert verdict_for(b"a   b\n", b"a b\n", "tokens") == "AC"
    assert verdict_for(b"0.3333334\n", b"0.3333333\n", "float") == "AC"
    assert verdict_for(b"0.3334\n", b"0.3333\n", "float") == "WA"
