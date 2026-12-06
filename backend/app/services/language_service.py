"""The station-wide language catalog and its admission rule."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.judge.execution import supports_language
from app.models import LanguageProfile


def is_enabled(profile: LanguageProfile) -> bool:
    return profile.enabled and supports_language(profile.language_key)


async def enabled_profiles(db: AsyncSession) -> list[LanguageProfile]:
    profiles = await db.scalars(
        select(LanguageProfile)
        .where(LanguageProfile.enabled.is_(True))
        .order_by(LanguageProfile.id)
    )
    return [profile for profile in profiles if is_enabled(profile)]


async def enabled_keys(db: AsyncSession) -> list[str]:
    return [profile.language_key for profile in await enabled_profiles(db)]


async def require_enabled(db: AsyncSession, language_key: str) -> LanguageProfile:
    profile = await db.scalar(
        select(LanguageProfile).where(LanguageProfile.language_key == language_key)
    )
    if profile is None or not is_enabled(profile):
        raise AppError("LANGUAGE_NOT_ALLOWED", "站点当前未启用该评测语言", 422)
    return profile
