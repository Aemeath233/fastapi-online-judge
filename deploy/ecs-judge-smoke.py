"""Verify broker, Worker and real judge without adding a formal submission."""

import asyncio

from sqlalchemy import select

from app.core.db import session_scope
from app.models import LanguageProfile, ProblemVersion, User
from app.services.trial_runs import enqueue_trial, read_trial


async def main() -> None:
    async with session_scope() as db:
        owner = await db.scalar(
            select(User.id)
            .where(User.role == "admin", User.status == "active")
            .order_by(User.id)
            .limit(1)
        )
        profile = await db.scalar(
            select(LanguageProfile.id).where(
                LanguageProfile.language_key == "python3", LanguageProfile.enabled.is_(True)
            )
        )
        # This internal custom-input run only needs the saved limits and checker.
        # Archiving the problem keeps its published snapshots usable for the probe.
        version = await db.scalar(
            select(ProblemVersion.id)
            .where(ProblemVersion.status == "published")
            .order_by(ProblemVersion.id)
            .limit(1)
        )
    if owner is None or profile is None or version is None:
        raise SystemExit(
            "Judge check requires an active administrator, an enabled Python profile "
            "and a published problem version, including archived problems."
        )
    trial = await enqueue_trial(
        owner_id=owner,
        profile_id=profile,
        version_id=version,
        mode="custom",
        source="print(int(input()) * 2)",
        custom_input="21\n",
        sample_ordinal=None,
    )
    async with asyncio.timeout(95):
        while True:
            result = await read_trial(trial, owner)
            if result.state not in ("QUEUED", "RUNNING"):
                break
            await asyncio.sleep(1)
    if (
        result.state != "FINISHED"
        or len(result.cases) != 1
        or result.cases[0].status != "OK"
        or result.cases[0].stdout.strip() != "42"
    ):
        raise SystemExit(f"Real smoke run did not return the expected output ({result.state}).")
    print("Real Worker/go-judge smoke returned 42.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:
        raise SystemExit(f"Real judge smoke failed: {type(error).__name__}") from None
