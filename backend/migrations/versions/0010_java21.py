"""Add the Java 21 language profile."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010_java21"
down_revision = "0009_study_lists"
branch_labels = None
depends_on = None


def upgrade() -> None:
    table = sa.table(
        "language_profiles",
        sa.column("language_key", sa.String()),
        sa.column("display_name", sa.String()),
        sa.column("profile_version", sa.String()),
        sa.column("environment_version", sa.String()),
        sa.column("source_filename", sa.String()),
        sa.column("artifact_name", sa.String()),
        sa.column("compile_argv", JSONB()),
        sa.column("run_argv", JSONB()),
        sa.column("defaults", JSONB()),
        sa.column("source_max_bytes", sa.Integer()),
        sa.column("enabled", sa.Boolean()),
    )
    op.bulk_insert(
        table,
        [
            {
                "language_key": "java21",
                "display_name": "Java 21",
                "profile_version": "java21-openjdk-v1",
                "environment_version": "OpenJDK 21",
                "source_filename": "Main.java",
                "artifact_name": "main.jar",
                "compile_argv": [
                    "/bin/sh",
                    "-c",
                    "mkdir classes && "
                    "/usr/bin/javac -J-Xmx192m -J-XX:+UseSerialGC "
                    "-J-XX:ActiveProcessorCount=1 -encoding UTF-8 -proc:none "
                    "-d classes Main.java && "
                    "/usr/bin/jar -J-Xmx64m -J-XX:+UseSerialGC "
                    "-J-XX:ActiveProcessorCount=1 --create "
                    "--main-class Main -C classes . > main.jar",
                ],
                "run_argv": [
                    "/usr/bin/java",
                    "-Xms8m",
                    "-Xmx128m",
                    "-XX:+UseSerialGC",
                    "-XX:ActiveProcessorCount=1",
                    "-XX:TieredStopAtLevel=1",
                    "-jar",
                    "/w/main.jar",
                ],
                "defaults": {
                    "cpu_ms": 1000,
                    "wall_ms": 3000,
                    "memory_bytes": 268435456,
                    "output_bytes": 4194304,
                },
                "source_max_bytes": 65536,
                "enabled": True,
            }
        ],
    )


def downgrade() -> None:
    op.execute("DELETE FROM language_profiles WHERE language_key = 'java21'")
