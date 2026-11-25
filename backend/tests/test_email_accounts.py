"""Email flows against PostgreSQL, Redis, and a loopback SMTP listener."""

from __future__ import annotations

import asyncio
import re
import smtplib
from collections.abc import AsyncIterator
from datetime import timedelta
from email import policy
from email.parser import BytesParser

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.core.db import session_scope
from app.models.user import EmailChallenge, User
from app.services import auth_service, email_delivery
from tests.conftest import get_csrf, login, register, write

AUTH = "/api/v1/auth"
ADDRESS = "member@example.com"
PASSWORD = "test-password-123"


@pytest.fixture
async def smtp(monkeypatch) -> AsyncIterator[list[tuple[str, str]]]:
    messages: list[tuple[str, str]] = []

    async def receive(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            writer.write(b"220 local SMTP test\r\n")
            await writer.drain()
            data: list[bytes] | None = None
            while line := await reader.readline():
                verb = line.partition(b" ")[0].strip().upper()
                if data is not None:
                    if line == b".\r\n":
                        mail = BytesParser(policy=policy.default).parsebytes(b"".join(data))
                        messages.append((str(mail["To"]), str(mail.get_content())))
                        data = None
                        reply = b"250 accepted\r\n"
                    else:
                        data.append(line)
                        continue
                elif verb == b"DATA":
                    data = []
                    reply = b"354 send data\r\n"
                elif verb == b"QUIT":
                    writer.write(b"221 bye\r\n")
                    await writer.drain()
                    return
                else:
                    reply = b"250 OK\r\n"
                writer.write(reply)
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async with await asyncio.start_server(receive, "127.0.0.1", 0) as server:
        settings = get_settings()
        monkeypatch.setattr(settings, "email_accounts_enabled", True)
        monkeypatch.setattr(settings, "email_code_secret", SecretStr("test-only-code-key-" * 3))
        monkeypatch.setattr(settings, "smtp_host", "127.0.0.1")
        monkeypatch.setattr(settings, "smtp_port", server.sockets[0].getsockname()[1])
        monkeypatch.setattr(settings, "smtp_from", "oj@example.com")
        monkeypatch.setattr(settings, "smtp_security", "plain")
        yield messages


async def issue(client, purpose: str, email: str = ADDRESS):
    return await write(
        client, "POST", f"{AUTH}/email/code", json={"email": email, "purpose": purpose}
    )


async def deliver_proof(response, messages, email: str = ADDRESS) -> dict[str, str]:
    assert response.status_code == 202, response.json()
    assert await email_delivery.deliver_one()
    recipient, body = messages[-1]
    assert recipient == email
    code = re.search(r"\b[0-9]{8}\b", body)
    assert code is not None
    return {"email": email, "challenge_id": response.json()["challenge_id"], "code": code[0]}


@pytest.mark.asyncio
async def test_production_missing_mail_refuses_unverified_registration(client, monkeypatch):
    assert (await register(client, "legacy", PASSWORD)).status_code == 201
    monkeypatch.setattr(get_settings(), "app_env", "prod")
    status = (await client.get(f"{AUTH}/email/status")).json()
    assert status == {"verification_required": True, "available": False}
    assert (await register(client, "unverified", PASSWORD)).status_code == 503
    assert (await login(client, "legacy", PASSWORD)).status_code == 200


@pytest.mark.asyncio
async def test_register_with_delivered_code_and_race_cooldown(client, app, smtp):
    assert (await register(client, "unverified", PASSWORD)).status_code == 422
    headers = await get_csrf(client)
    payload = {"purpose": "register", "email": " Member@EXAMPLE.COM "}
    replies = await asyncio.gather(
        *[client.post(f"{AUTH}/email/code", headers=headers, json=payload) for _ in range(2)]
    )
    assert sorted(reply.status_code for reply in replies) == [202, 429]
    denied = next(reply for reply in replies if reply.status_code == 429)
    assert 0 < int(denied.headers["Retry-After"]) <= 60
    proof = await deliver_proof(next(reply for reply in replies if reply.status_code == 202), smtp)
    assert not await email_delivery.deliver_one()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as other:
        reused = await write(
            other,
            "POST",
            f"{AUTH}/register",
            json={
                **proof,
                "username": "other",
                "password": PASSWORD,
            },
        )
        assert reused.status_code == 422

    data = {**proof, "username": "member", "password": PASSWORD}
    registered = await write(client, "POST", f"{AUTH}/register", json=data)
    assert registered.status_code == 201 and "email" not in registered.json()["user"]
    assert (await write(client, "POST", f"{AUTH}/register", json=data)).status_code == 422
    record = await client.get(f"{AUTH}/email")
    assert record.json()["email"] == ADDRESS and record.json()["verified_at"]
    assert record.headers["Cache-Control"] == "private, no-store"
    public = await client.get("/api/v1/users/member")
    assert "email" not in public.json()["user"]


@pytest.mark.asyncio
async def test_limits_purpose_and_expiry(client, smtp):
    assert (await issue(client, "bind")).status_code == 401
    proof = await deliver_proof(await issue(client, "register"), smtp)
    wrong_purpose = await write(
        client,
        "POST",
        f"{AUTH}/email/reset-password",
        json={
            **proof,
            "new_password": PASSWORD,
        },
    )
    assert wrong_purpose.status_code == 422
    data = {**proof, "username": "member", "password": PASSWORD}
    wrong = "12345678" if proof["code"] != "12345678" else "00000000"
    for _ in range(5):
        reply = await write(client, "POST", f"{AUTH}/register", json={**data, "code": wrong})
        assert reply.status_code == 422
    assert (await write(client, "POST", f"{AUTH}/register", json=data)).status_code == 422
    async with session_scope() as db:
        row = await db.get(EmailChallenge, proof["challenge_id"])
        assert row is not None and row.failures == 5 and row.used_at is None
        assert proof["code"] not in {row.code_mac, row.id}
        row.created_at -= timedelta(minutes=2)
    second = await deliver_proof(await issue(client, "register"), smtp)
    async with session_scope() as db:
        await db.execute(
            update(EmailChallenge)
            .where(EmailChallenge.id == second["challenge_id"])
            .values(expires_at=func.clock_timestamp() - timedelta(seconds=1))
        )
    response = await write(client, "POST", f"{AUTH}/register", json={**data, **second})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_legacy_binding_and_private_recovery(client, app, smtp):
    async with session_scope() as db:
        await auth_service.create_user(db, username="legacy", password=PASSWORD)
    assert (await login(client, "legacy", PASSWORD)).status_code == 200
    assert (await client.get(f"{AUTH}/email")).json() == {"email": None, "verified_at": None}
    proof = await deliver_proof(await issue(client, "bind"), smtp)
    bind_url = f"{AUTH}/email/bind"
    wrong = await write(client, "POST", bind_url, json={**proof, "current_password": "wrong"})
    assert wrong.status_code == 401 and wrong.json()["code"] == "INVALID_CREDENTIALS"
    bound = await write(client, "POST", bind_url, json={**proof, "current_password": PASSWORD})
    assert bound.status_code == 200
    assert bound.json()["email"] == ADDRESS
    async with session_scope() as db:
        await db.execute(
            update(EmailChallenge).values(created_at=func.now() - timedelta(minutes=2))
        )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as recovery:
        unknown = await issue(recovery, "reset", "unknown@example.com")
        assert unknown.status_code == 202 and await email_delivery.deliver_one()
        assert len(smtp) == 1
        known = await issue(recovery, "reset")
        assert list(known.json()) == list(unknown.json())
        assert known.json()["resend_after_seconds"] == unknown.json()["resend_after_seconds"]
        proof = await deliver_proof(known, smtp)
        new_password = " new-password-16 "
        result = await write(
            recovery,
            "POST",
            f"{AUTH}/email/reset-password",
            json={
                **proof,
                "new_password": new_password,
            },
        )
        assert result.status_code == 204
        assert (await client.get(f"{AUTH}/me")).status_code == 401
        assert (
            await write(
                recovery,
                "POST",
                f"{AUTH}/email/reset-password",
                json={
                    **proof,
                    "new_password": new_password,
                },
            )
        ).status_code == 422
        assert (await login(recovery, "legacy", PASSWORD)).status_code == 401
        assert (await login(recovery, "legacy", new_password)).status_code == 200


@pytest.mark.asyncio
async def test_disabled_recovery_does_not_send(client, smtp):
    assert (await register(client, "before", PASSWORD)).status_code == 422
    proof = await deliver_proof(await issue(client, "register"), smtp)
    assert (
        await write(
            client,
            "POST",
            f"{AUTH}/register",
            json={
                **proof,
                "username": "member",
                "password": PASSWORD,
            },
        )
    ).status_code == 201
    async with session_scope() as db:
        user = await db.scalar(select(User).where(User.username == "member"))
        assert user is not None
        user.status = "disabled"
        await db.execute(
            update(EmailChallenge).values(created_at=func.now() - timedelta(minutes=2))
        )
    response = await issue(client, "reset")
    assert response.status_code == 202
    assert await email_delivery.deliver_one()
    assert len(smtp) == 1


async def test_mail_delivery_retries_after_transport_failure(client, smtp, monkeypatch, capsys):
    response = await issue(client, "register")
    assert response.status_code == 202
    challenge_id = response.json()["challenge_id"]

    def refused(*_args):
        raise smtplib.SMTPRecipientsRefused({ADDRESS: (450, b"temporarily unavailable")})

    with monkeypatch.context() as failure:
        failure.setattr(email_delivery, "send_code", refused)
        assert await email_delivery.deliver_one()
    output = capsys.readouterr().out
    assert not smtp and "email_delivery_failed" in output and ADDRESS not in output
    assert not await email_delivery.deliver_one()
    async with session_scope() as db:
        row = await db.get(EmailChallenge, challenge_id)
        assert row is not None and row.send_attempts == 1
        row.send_after = await db.scalar(select(func.clock_timestamp()))
    proof = await deliver_proof(response, smtp)
    assert (
        await write(
            client,
            "POST",
            f"{AUTH}/register",
            json={
                **proof,
                "username": "retried",
                "password": PASSWORD,
            },
        )
    ).status_code == 201
    assert not await email_delivery.deliver_one()


async def test_redis_failure_does_not_enqueue_mail(client, smtp, monkeypatch):
    def disconnected():
        raise OSError("simulated unavailable Redis")

    monkeypatch.setattr("app.core.ratelimit.get_redis", disconnected)
    response = await issue(client, "register")
    assert response.status_code == 503 and response.json()["code"] == "SERVICE_UNAVAILABLE"
    assert not await email_delivery.deliver_one()
