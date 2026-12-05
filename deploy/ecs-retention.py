"""Remove only old stamped OJ image tags with positively verified ownership."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta

MANAGED = re.compile(r"(fastapi-oj-(?:backend|frontend)):ecs-([a-f0-9]{40})")


def docker(*args: str) -> str:
    return subprocess.check_output(("docker", *args), text=True)


def removable_tags(
    images: list[dict], protected_ids: set[str], protected_tags: set[str], now: datetime
) -> list[str]:
    by_repository: dict[str, list[tuple[datetime, str, str]]] = {}
    for image in images:
        labels = image["Config"].get("Labels") or {}
        if labels.get("io.fastapi-oj.ecs-managed") != "true":
            continue
        created = datetime.fromisoformat(image["Created"].replace("Z", "+00:00"))
        for tag in image.get("RepoTags") or []:
            match = MANAGED.fullmatch(tag)
            if match and match[2] == labels.get("org.opencontainers.image.revision"):
                by_repository.setdefault(match[1], []).append((created, tag, image["Id"]))
    cutoff = now - timedelta(days=14)
    return [
        tag
        for entries in by_repository.values()
        for created, tag, image_id in sorted(entries, reverse=True)[3:]
        if created < cutoff and image_id not in protected_ids and tag not in protected_tags
    ]


def main() -> None:
    container_ids = docker("ps", "-aq").split()
    protected_ids = (
        set(docker("inspect", "-f", "{{.Image}}", *container_ids).split())
        if container_ids
        else set()
    )
    image_ids = set(
        docker("image", "ls", "--filter", "label=io.fastapi-oj.ecs-managed=true", "-q").split()
    )
    images = json.loads(docker("image", "inspect", *sorted(image_ids))) if image_ids else []
    tags = removable_tags(images, protected_ids, set(sys.argv[1:]), datetime.now(UTC))
    for tag in tags:
        # Docker refuses removal when the tag conflicts with a container added since inspection.
        subprocess.run(("docker", "image", "rm", tag), check=True)
    print(f"Expired OJ image tags removed: {len(tags)}")


if __name__ == "__main__":
    main()
