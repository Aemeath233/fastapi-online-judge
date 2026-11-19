"""P5-R 提交事务 IntegrityError 回滚分支的纯逻辑回归。

不依赖 PostgreSQL：用替身会话验证标量 ID 查询、显式账号重读、原异常保留
与命中记录后的重放调用；真实唯一约束路径由 tests/test_p5_remediation.py 覆盖。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError
from app.services import contest_service


class FakeResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class FakeDb:
    def __init__(self, user):
        self.user = user
        self.executed = 0

    async def execute(self, _statement):
        self.executed += 1
        return FakeResult(self.user)


def sentinel_error() -> IntegrityError:
    return IntegrityError("INSERT idempotency_records", {}, Exception("duplicate key"))


async def test_no_record_reraises_same_exception(monkeypatch):
    async def no_record(*_args):
        return None

    monkeypatch.setattr(contest_service, "_find_record", no_record)
    error = sentinel_error()
    with pytest.raises(IntegrityError) as info:
        await contest_service._replay_after_commit_conflict(
            FakeDb(None),
            error,
            user_id=3,
            contest_id=4,
            idempotency_key="rollback-key",
            request_hash="hash",
        )
    assert info.value is error


async def test_record_replays_with_reread_user(monkeypatch):
    record = SimpleNamespace(response={"submission_id": 9})
    current_user = SimpleNamespace(id=3, status="active", role="user")
    seen = {}

    async def found(db, user_id, scope, key):
        seen["lookup"] = (user_id, scope, key)
        return record

    async def replay(db, user, contest_id, existing, request_hash):
        seen["replay"] = (user, contest_id, existing, request_hash)
        return "accepted"

    monkeypatch.setattr(contest_service, "_find_record", found)
    monkeypatch.setattr(contest_service, "_handle_replay", replay)
    db = FakeDb(current_user)
    result = await contest_service._replay_after_commit_conflict(
        db,
        sentinel_error(),
        user_id=3,
        contest_id=4,
        idempotency_key="rollback-key",
        request_hash="hash",
    )
    assert result == "accepted"
    assert seen["lookup"] == (3, "submit.contest", "rollback-key")
    assert db.executed == 1
    assert seen["replay"] == (current_user, 4, record, "hash")


async def test_missing_user_rejects_without_original_payload(monkeypatch):
    async def found(*_args):
        return SimpleNamespace(response={"submission_id": 9})

    monkeypatch.setattr(contest_service, "_find_record", found)
    with pytest.raises(AppError) as info:
        await contest_service._replay_after_commit_conflict(
            FakeDb(None),
            sentinel_error(),
            user_id=3,
            contest_id=4,
            idempotency_key="rollback-key",
            request_hash="hash",
        )
    assert (info.value.code, info.value.status_code) == ("AUTH_REQUIRED", 401)
