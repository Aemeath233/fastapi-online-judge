"""Settings authorization, encrypted persistence, and runtime delivery."""

from __future__ import annotations

import smtplib
import socket

import pytest
from pydantic import SecretStr

from app.core.config import get_settings
from app.core.db import session_scope
from app.models.settings import SmtpSettings
from app.services import email_delivery
from tests.conftest import login, register, write
from tests.test_admin_accounts import make_admin
from tests.test_admin_problems import ADMIN_PASSWORD

SETTINGS = "/api/v1/admin/settings/smtp"
EMAIL_STATUS = "/api/v1/auth/email/status"
AUTHORIZATION = "fixture-mail-authorization-code"
CONFIG = {
    "host": "smtp.example.com",
    "port": 587,
    "security": "starttls",
    "username": "account@example.com",
    "sender": "sender@example.com",
    "password": AUTHORIZATION,
}


async def test_admin_smtp_settings_hot_reload(client, monkeypatch):
    assert (await client.get(SETTINGS)).status_code == 404
    assert (await register(client, "normaluser")).status_code == 201
    assert (await write(client, "PUT", SETTINGS, json=CONFIG)).status_code == 404

    await make_admin()
    assert (await login(client, "root", ADMIN_PASSWORD)).status_code == 200
    assert (await client.put(SETTINGS, json=CONFIG)).status_code == 403
    assert (await write(client, "PUT", SETTINGS, json=CONFIG)).status_code == 503
    settings = get_settings()
    monkeypatch.setattr(settings, "email_code_secret", SecretStr("fixture-email-key-" * 3))
    monkeypatch.setattr(settings, "email_accounts_enabled", True)
    assert not (await client.get(EMAIL_STATUS)).json()["available"]

    saved = await write(client, "PUT", SETTINGS, json=CONFIG)
    assert saved.status_code == 200, saved.text
    assert saved.headers["cache-control"] == "private, no-store"
    assert saved.json()["password_set"] and saved.json()["configured"]
    assert saved.json()["source"] == "database"
    assert AUTHORIZATION not in saved.text
    assert "password" not in saved.json()
    async with session_scope() as db:
        row = await db.get(SmtpSettings, 1)
        assert row is not None and AUTHORIZATION.encode() not in row.encrypted_config

    assert (await client.get(EMAIL_STATUS)).json()["available"]
    assert (
        await write(
            client, "PUT", SETTINGS, json={**CONFIG, "password": None, "sender": "new@example.com"}
        )
    ).status_code == 200
    assert (
        await write(
            client, "PUT", SETTINGS, json={**CONFIG, "password": None, "host": "other.example.com"}
        )
    ).status_code == 422

    sent = []

    def capture(config, recipient, subject, body):
        assert config.managed and config.password.get_secret_value() == AUTHORIZATION
        sent.append((config.sender, recipient, subject, body))

    monkeypatch.setattr(email_delivery, "send_mail", capture)
    assert (
        await write(client, "POST", f"{SETTINGS}/test", json={"recipient": "inbox@example.com"})
    ).status_code == 204
    assert sent[0][:2] == ("new@example.com", "inbox@example.com")
    issued = await write(
        client,
        "POST",
        "/api/v1/auth/email/code",
        json={"email": "member@example.com", "purpose": "register"},
    )
    assert issued.status_code == 202, issued.text
    assert await email_delivery.deliver_one()
    assert sent[1][0:2] == ("new@example.com", "member@example.com")
    assert "验证码" in sent[1][2]

    def refused(*_args):
        raise smtplib.SMTPAuthenticationError(535, AUTHORIZATION.encode())

    monkeypatch.setattr(email_delivery, "send_mail", refused)
    response = await write(
        client, "POST", f"{SETTINGS}/test", json={"recipient": "inbox@example.com"}
    )
    assert response.status_code == 503 and AUTHORIZATION not in response.text
    monkeypatch.setattr(settings, "email_code_secret", SecretStr("rotated-email-key-" * 3))
    assert not (await client.get(EMAIL_STATUS)).json()["available"]
    assert not (await client.get(SETTINGS)).json()["configured"]


@pytest.mark.parametrize("address", ["127.0.0.1", "10.1.0.2", "::ffff:10.1.0.2", "169.254.169.254"])
def test_managed_smtp_refuses_nonpublic_dns_answers(monkeypatch, address):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kw: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, 587)),
        ],
    )
    with pytest.raises(ValueError, match="public addresses"):
        email_delivery._open_public_socket("smtp.example.com", 587, 6)
