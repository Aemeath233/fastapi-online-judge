"""Validate and serve version-bound statement files."""

import base64
import binascii
import hashlib
from urllib.parse import quote

from fastapi import Response
from sqlalchemy import delete, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import AttachmentBlob, VersionAttachment
from app.schemas.attachment import (
    ATTACHMENT_COUNT,
    ATTACHMENT_FILE_BYTES,
    ATTACHMENT_NAME,
    ATTACHMENT_TOTAL_BYTES,
    AttachmentChanges,
    AttachmentInfo,
)

_IMAGE_SIGNATURES = {
    "png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    "jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "gif": ("image/gif", (b"GIF87a", b"GIF89a")),
    "webp": ("image/webp", (b"RIFF",)),
}
_DOWNLOAD_EXTENSIONS = {"pdf", "txt", "csv", "zip"}
_RESERVED = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"{prefix}{n}" for prefix in ("com", "lpt") for n in range(1, 10)),
}


def attachment_error(message: str, path: str = "attachments") -> AppError:
    return AppError(
        "VALIDATION_ERROR",
        message,
        422,
        {"errors": [{"code": "ATTACHMENT_INVALID", "path": path, "message": message}]},
    )


def file_extension(filename: str) -> str:
    if not ATTACHMENT_NAME.fullmatch(filename) or filename.split(".")[0].lower() in _RESERVED:
        raise attachment_error("附件文件名无效，请使用字母、数字、点、下划线或连字符", filename)
    extension = filename.rsplit(".", 1)[1].lower()
    if extension not in _IMAGE_SIGNATURES and extension not in _DOWNLOAD_EXTENSIONS:
        raise attachment_error("附件仅支持 PNG、JPEG、GIF、WebP、PDF、TXT、CSV 和 ZIP", filename)
    return extension


def image_type(filename: str, content: bytes) -> str | None:
    extension = file_extension(filename)
    if not 0 < len(content) <= ATTACHMENT_FILE_BYTES:
        raise attachment_error("附件不得为空，单个文件最多 5 MiB", filename)
    image = _IMAGE_SIGNATURES.get(extension)
    if image is None:
        return None
    media_type, signatures = image
    if not content.startswith(signatures) or (extension == "webp" and content[8:12] != b"WEBP"):
        raise attachment_error("图片内容与文件扩展名不匹配", filename)
    return media_type


async def list_attachments(db: AsyncSession, version_id: int) -> list[AttachmentInfo]:
    rows = await db.execute(
        select(VersionAttachment.filename, VersionAttachment.image_type, AttachmentBlob.size)
        .join(AttachmentBlob, AttachmentBlob.digest == VersionAttachment.digest)
        .where(VersionAttachment.version_id == version_id)
        .order_by(VersionAttachment.filename)
    )
    return [
        AttachmentInfo(filename=row.filename, size=row.size, is_image=row.image_type is not None)
        for row in rows
    ]


async def clone_attachments(db: AsyncSession, source_id: int, target_id: int) -> None:
    from sqlalchemy import literal

    await db.execute(
        insert(VersionAttachment).from_select(
            ["version_id", "filename", "digest", "image_type"],
            select(
                literal(target_id),
                VersionAttachment.filename,
                VersionAttachment.digest,
                VersionAttachment.image_type,
            ).where(VersionAttachment.version_id == source_id),
        )
    )


async def change_attachments(
    db: AsyncSession,
    version_id: int,
    additions: list[tuple[str, bytes]],
    removals: list[str] | None = None,
) -> None:
    """Caller holds the problem/version lock and owns the publication transaction."""
    current = await list_attachments(db, version_id)
    removed = set(removals or [])
    if removed - {file.filename for file in current}:
        raise attachment_error("待移除的附件不存在")
    retained = [file for file in current if file.filename not in removed]
    names = [file.filename.lower() for file in retained] + [name.lower() for name, _ in additions]
    if len(names) != len(set(names)):
        raise attachment_error("附件文件名不能重复（忽略大小写）")
    if len(names) > ATTACHMENT_COUNT:
        raise attachment_error("一道题最多 10 个附件")
    if (
        sum(file.size for file in retained) + sum(len(data) for _, data in additions)
        > ATTACHMENT_TOTAL_BYTES
    ):
        raise attachment_error("附件合计不能超过 15 MiB")
    if removed:
        await db.execute(
            delete(VersionAttachment).where(
                VersionAttachment.version_id == version_id,
                VersionAttachment.filename.in_(removed),
            )
        )
    for filename, content in additions:
        media_type = image_type(filename, content)
        digest = hashlib.sha256(content).hexdigest()
        await db.execute(
            pg_insert(AttachmentBlob)
            .values(
                digest=digest,
                size=len(content),
                content=content,
            )
            .on_conflict_do_nothing(index_elements=[AttachmentBlob.digest])
        )
        db.add(
            VersionAttachment(
                version_id=version_id, filename=filename, digest=digest, image_type=media_type
            )
        )
    await db.flush()


def decode_uploads(changes: AttachmentChanges) -> list[tuple[str, bytes]]:
    if (
        sum(len(file.content_base64) for file in changes.add)
        > 4 * (ATTACHMENT_TOTAL_BYTES // 3) + 4 * ATTACHMENT_COUNT
    ):
        raise attachment_error("附件合计不能超过 15 MiB")
    try:
        return [
            (file.filename, base64.b64decode(file.content_base64, validate=True))
            for file in changes.add
        ]
    except (binascii.Error, ValueError) as exc:
        raise attachment_error("附件内容编码无效") from exc


async def attachment_response(db: AsyncSession, version_id: int, filename: str) -> Response:
    row = (
        await db.execute(
            select(VersionAttachment.image_type, AttachmentBlob.content)
            .join(AttachmentBlob, AttachmentBlob.digest == VersionAttachment.digest)
            .where(
                VersionAttachment.version_id == version_id, VersionAttachment.filename == filename
            )
        )
    ).one_or_none()
    if row is None:
        raise AppError("NOT_FOUND", "附件不存在", 404)
    disposition = "inline" if row.image_type else "attachment"
    return Response(
        row.content,
        media_type=row.image_type or "application/octet-stream",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(filename)}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cross-Origin-Resource-Policy": "same-origin",
        },
    )
