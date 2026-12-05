"""Prove only old unused managed OJ tags are retention candidates."""

from datetime import UTC, datetime
from pathlib import Path
from runpy import run_path

removable_tags = run_path(str(Path(__file__).resolve().parents[2] / "deploy" / "ecs-retention.py"))[
    "removable_tags"
]


def test_retention_ignores_other_projects_aliases_and_rollback():
    now = datetime(2026, 12, 3, tzinfo=UTC)
    images = []
    for index in range(9):
        revision = str(index) * 40
        images.append(
            {
                "Id": str(index),
                "Created": "2026-12-02T00:00:00Z" if index > 5 else "2026-11-01T00:00:00Z",
                "Config": {
                    "Labels": {
                        "io.fastapi-oj.ecs-managed": "false" if index == 3 else "true",
                        "org.opencontainers.image.revision": revision,
                    }
                },
                "RepoTags": [f"fastapi-oj-backend:ecs-{revision}", f"other-app:ecs-{revision}"],
            }
        )
    old_rollback = f"fastapi-oj-backend:ecs-{'1' * 40}"
    removed = removable_tags(images, {"2"}, {old_rollback}, now)
    assert set(removed) == {f"fastapi-oj-backend:ecs-{str(i) * 40}" for i in (0, 4, 5)}
