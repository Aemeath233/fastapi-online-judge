"""Administrator settings for the outbound email service."""

from __future__ import annotations

import asyncio
import smtplib

from fastapi import APIRouter, Request, Response

from app.api.deps import AdminUser, DbSession
from app.core.errors import AppError
from app.core.ratelimit import enforce_rate_limit
from app.schemas.settings import SmtpSettingsRequest, SmtpSettingsResponse, SmtpTestRequest
from app.services import audit, email_delivery, smtp_settings

router = APIRouter(prefix="/admin/settings/smtp", tags=["admin-settings"])


@router.get("", response_model=SmtpSettingsResponse)
async def get_smtp(response: Response, db: DbSession) -> SmtpSettingsResponse:
    response.headers["Cache-Control"] = "private, no-store"
    return await smtp_settings.read_settings(db)


@router.put("", response_model=SmtpSettingsResponse)
async def put_smtp(
    body: SmtpSettingsRequest, request: Request, response: Response, db: DbSession, user: AdminUser
) -> SmtpSettingsResponse:
    await smtp_settings.save_settings(db, body)
    await audit.record(
        db,
        actor_id=user.id,
        action="smtp.settings.update",
        object_type="smtp_settings",
        object_id=1,
        summary="更新邮件服务配置",
        request_id=getattr(request.state, "request_id", None),
    )
    await db.commit()
    return await get_smtp(response, db)


@router.post("/test", status_code=204)
async def test_smtp(body: SmtpTestRequest, db: DbSession, user: AdminUser) -> Response:
    config = await smtp_settings.effective_config(db)
    if config is None or not config.configured:
        raise AppError("SERVICE_UNAVAILABLE", "请先保存可用的 SMTP 配置", 503)
    admin_id = user.id
    await db.rollback()
    await enforce_rate_limit(f"smtp-test:{admin_id}", 5, 300, fail_closed=True)
    try:
        await asyncio.to_thread(
            email_delivery.send_mail,
            config,
            body.recipient,
            "FastAPI OJ 测试邮件",
            "这是一封 FastAPI OJ 邮件服务测试邮件。收到本邮件表示发信配置可用。",
        )
    except (ValueError, OSError, smtplib.SMTPException) as exc:
        if isinstance(exc, smtplib.SMTPAuthenticationError):
            message = "SMTP 认证失败，请检查用户名和授权码"
        else:
            message = "SMTP 未接收测试邮件，请检查服务器、端口、加密方式和发件地址"
        raise AppError("SERVICE_UNAVAILABLE", message, 503) from None
    return Response(status_code=204)
