"""判题纯函数：比较器、单位换算、沙箱状态映射、幂等哈希与时限层次。"""

from __future__ import annotations

import pytest

from app.core.config import get_settings
from app.judge.client import FileError, JudgeResult
from app.judge.compare import bytes_to_mib, compare_exact, compare_tokens, ns_to_ms, verdict_for
from app.judge.runner import _map_run_result
from app.services.submission_service import rejudge_request_hash, submission_request_hash
from app.tasks.judge import judge_run_task

settings = get_settings()


@pytest.mark.parametrize(
    ("actual", "expected", "equal"),
    [
        (b"1 2\n", b"1\t2", True),
        (b"1   2 \n\n", b"1 2", True),
        (b" 1\r\n2\r\n", b"1 2", True),
        (b"", b"", True),
        (b"", b" \n", True),
        (b"1", b"1.0", False),
        (b"1 \xc2\xa0 2", b"1 2", False),  # Unicode 空格是普通字节
        (b"1 2 3", b"1 2", False),
        (b"\x00\xff\xfe", b"\x00\xff\xfe", True),
    ],
)
def test_compare_tokens(actual: bytes, expected: bytes, equal: bool) -> None:
    assert compare_tokens(actual, expected) is equal


@pytest.mark.parametrize(
    ("actual", "expected", "equal"),
    [
        (b"3\n", b"3\n", True),
        (b"3\n", b"3", False),
        (b"3 \n", b"3\n", False),
        (b"3\r\n", b"3\n", False),
        (b"\xff\xfe", b"\xff\xfe", True),
        (b"\xff\xfe", b"\xfe\xff", False),
    ],
)
def test_compare_exact(actual: bytes, expected: bytes, equal: bool) -> None:
    assert compare_exact(actual, expected) is equal


def test_verdict_for() -> None:
    assert verdict_for(b"1 2", b"1\t2", "tokens") == "AC"
    assert verdict_for(b"1 2", b"1\t2", "exact") == "WA"
    assert verdict_for(b"3\r\n", b"3\n", "exact") == "WA"


@pytest.mark.parametrize(
    ("ns", "ms"),
    [(0, 0), (1_000_000, 1), (1_499_999, 1), (1_500_000, 2), (1_234_567, 1), (999_999_999, 1000)],
)
def test_ns_to_ms(ns: int, ms: int) -> None:
    assert ns_to_ms(ns) == ms


def test_bytes_to_mib() -> None:
    assert bytes_to_mib(268435456) == 256.0
    assert bytes_to_mib(65536) == 0.0625


def _result(status: str, exit_status: int = 0, memory: int = 1024) -> JudgeResult:
    return JudgeResult(status=status, exit_status=exit_status, memory_bytes=memory)


def test_map_run_result_success_and_compare() -> None:
    verdict, exit_code, signal, memory = _map_run_result(
        _result("Accepted"), b"3\n", b"3\n", "tokens", 1024
    )
    assert (verdict, exit_code, signal, memory) == ("AC", 0, None, 1024)
    verdict, *_ = _map_run_result(_result("Accepted"), b"4\n", b"3\n", "tokens", 1024)
    assert verdict == "WA"


@pytest.mark.parametrize(
    ("result", "verdict", "exit_code", "signal"),
    [
        (_result("Time Limit Exceeded", 9), "TLE", None, None),
        (_result("Memory Limit Exceeded", 9), "MLE", None, None),
        (_result("Output Limit Exceeded", 25), "OLE", None, None),
        (_result("Nonzero Exit Status", 3), "RE", 3, None),
        (_result("Signalled", 11), "RE", None, 11),
        (_result("Dangerous Syscall"), "RE", None, None),
    ],
)
def test_map_run_result_failures(
    result: JudgeResult, verdict: str, exit_code: int | None, signal: int | None
) -> None:
    mapped = _map_run_result(result, b"", b"", "tokens", 1024)
    assert mapped[0] == verdict
    assert (mapped[1], mapped[2]) == (exit_code, signal)


def test_map_run_result_size_error_and_unknown() -> None:
    oversized = _map_run_result(_result("Accepted"), b"x" * 1025, b"", "tokens", 1024)
    assert oversized[0] == "OLE"

    result = _result("File Error")
    result.file_errors = [FileError(name="/w/.out", type="CopyOutOpen")]
    with pytest.raises(RuntimeError):
        _map_run_result(result, b"", b"", "tokens", 1024)
    with pytest.raises(RuntimeError):
        _map_run_result(_result("Some New Status"), b"", b"", "tokens", 1024)


def test_request_hash_is_deterministic_and_scope_sensitive() -> None:
    first = submission_request_hash("12", "cpp17", "int main(){}")
    assert first == submission_request_hash("12", "cpp17", "int main(){}")
    assert first != submission_request_hash("12", "cpp17", "int main(){ }")
    assert first != submission_request_hash("13", "cpp17", "int main(){}")
    rejudge_a = rejudge_request_hash(7, None)
    assert rejudge_a != rejudge_request_hash(7, "环境故障")
    assert rejudge_a == rejudge_request_hash(7, None)


def test_timeout_hierarchy() -> None:
    # 由内到外递增：单点墙钟 < HTTP 超时 < attempt 总预算 < Celery soft < hard
    assert settings.judge_compile_wall_ms / 1000 < settings.judge_total_budget_seconds
    assert settings.judge_http_timeout_seconds < settings.judge_total_budget_seconds
    assert settings.judge_total_budget_seconds < int(judge_run_task.soft_time_limit or 0)
    assert int(judge_run_task.soft_time_limit or 0) < int(judge_run_task.time_limit or 0)
    assert settings.judge_heartbeat_seconds < settings.judge_lease_seconds
