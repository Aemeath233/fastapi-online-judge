"""Load attempt-bound input and resolve resource limits."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from app.core.db import session_factory
from app.judge.errors import DeterministicError, InfrastructureError
from app.models import JudgeRun, LanguageProfile, ProblemVersion, Submission, TestCase, TestSuite


@dataclass(slots=True)
class AttemptContext:
    run: JudgeRun
    submission: Submission
    version: ProblemVersion
    profile: LanguageProfile
    cases: list[TestCase]
    storage_key: str
    limits: dict[str, int]


def _merge_limits(
    version_limits: dict[str, Any] | None, defaults: dict[str, Any]
) -> dict[str, int]:
    source = version_limits or {}
    result: dict[str, int] = {}
    for key in ("cpu_ms", "wall_ms", "memory_bytes", "output_bytes"):
        value = source.get(key) if source.get(key) is not None else defaults.get(key)
        if value is None:
            raise DeterministicError("LIMITS_INVALID", "题目资源限制配置无效")
        result[key] = int(value)
    if any(result[k] <= 0 for k in result):
        raise DeterministicError("LIMITS_INVALID", "题目资源限制配置无效")
    return result


async def _load_context(run_id: int, token: str) -> AttemptContext:
    async with session_factory() as db:
        run = (await db.execute(select(JudgeRun).where(JudgeRun.id == run_id))).scalar_one_or_none()
        if run is None or run.attempt_token != token:
            raise InfrastructureError("LEASE_LOST", "run 已被重新领取")
        submission = await db.get(Submission, run.submission_id)
        if submission is None:
            raise DeterministicError("SUBMISSION_MISSING", "提交记录缺失")
        version = await db.get(ProblemVersion, submission.problem_version_id)
        if version is None:
            raise DeterministicError("VERSION_MISSING", "题目版本缺失")
        profile = await db.get(LanguageProfile, submission.language_profile_id)
        if profile is None:
            raise DeterministicError("LANGUAGE_MISSING", "语言 profile 缺失")
        if version.test_suite_id is None:
            raise DeterministicError("TEST_SUITE_MISSING", "题目版本未绑定测试数据")
        suite = await db.get(TestSuite, version.test_suite_id)
        if suite is None:
            raise DeterministicError("TEST_SUITE_MISSING", "测试数据缺失")
        cases = list(
            (
                await db.execute(
                    select(TestCase)
                    .where(TestCase.test_suite_id == suite.id)
                    .order_by(TestCase.ordinal)
                )
            )
            .scalars()
            .all()
        )
        if not cases:
            raise DeterministicError("TEST_SUITE_EMPTY", "测试数据为空")
        limits = _merge_limits(version.limits, profile.defaults)
        return AttemptContext(
            run=run,
            submission=submission,
            version=version,
            profile=profile,
            cases=cases,
            storage_key=suite.storage_key,
            limits=limits,
        )
