#!/usr/bin/env bash
# P6 备份：PostgreSQL 自定义格式 + 私有测试数据卷 + SHA256 清单。
# 依赖：pg_dump、pg_isready、psql、tar、sha256sum。
set -euo pipefail

: "${DATABASE_URL:?需要 DATABASE_URL（postgresql+psycopg://... 或 postgresql://...）}"
TEST_DATA_DIR="${TEST_DATA_DIR:-data/testdata}"
BACKUP_ROOT="${BACKUP_ROOT:-backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
STAMP="${BACKUP_STAMP:-$(date -u +%Y%m%dT%H%M%SZ)}"
PG_URL="${DATABASE_URL/postgresql+psycopg/postgresql}"
DIR="$BACKUP_ROOT/$STAMP"

# Git Bash 下 C:\... 会被 tar 当作远程主机；有 cygpath 时转 /c/...。
to_local_path() {
  if command -v cygpath >/dev/null 2>&1; then cygpath -u "$1"; else printf '%s' "$1"; fi
}

for cmd in pg_dump pg_isready psql tar sha256sum; do
  command -v "$cmd" >/dev/null 2>&1 || {
    echo "缺少命令：$cmd" >&2
    exit 1
  }
done
[ -d "$TEST_DATA_DIR" ] || {
  echo "测试数据目录不存在：$TEST_DATA_DIR" >&2
  exit 1
}

pg_isready -d "$PG_URL" >/dev/null || {
  echo "数据库不可达：$PG_URL" >&2
  exit 1
}

mkdir -p "$DIR"
started=$(date +%s)

echo "[backup] dump database -> $DIR/db.dump"
pg_dump "$PG_URL" --format=custom --no-owner --no-privileges --file "$DIR/db.dump"

echo "[backup] archive test data -> $DIR/testdata.tar.gz"
TEST_DATA_LOCAL=$(to_local_path "$TEST_DATA_DIR")
ARCHIVE_LOCAL=$(to_local_path "$DIR/testdata.tar.gz")
tar -C "$(dirname "$TEST_DATA_LOCAL")" -czf "$ARCHIVE_LOCAL" "$(basename "$TEST_DATA_LOCAL")"

counts=$(psql "$PG_URL" -At -F, -c \
  "select (select count(*) from users),(select count(*) from problems),(select count(*) from submissions),(select count(*) from contests),(select count(*) from test_suites)")
alembic_version=$(psql "$PG_URL" -At -c "select version_num from alembic_version" 2>/dev/null || echo "unknown")
git_commit=$(git -C "$(dirname "$0")/../.." rev-parse --short HEAD 2>/dev/null || echo "unknown")
db_dump_sha=$(sha256sum < "$DIR/db.dump" | awk '{print $1}')
testdata_sha=$(sha256sum < "$DIR/testdata.tar.gz" | awk '{print $1}')
db_size=$(wc -c < "$DIR/db.dump")
testdata_size=$(wc -c < "$DIR/testdata.tar.gz")
finished=$(date +%s)

cat > "$DIR/manifest.json" <<EOF
{
  "format_version": 1,
  "created_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "database_url_sanitized": "$(echo "$PG_URL" | sed -E 's#(://)[^@/]+@#\1***@#')",
  "alembic_version": "$alembic_version",
  "git_commit": "$git_commit",
  "counts": {"users": $(echo "$counts" | cut -d, -f1), "problems": $(echo "$counts" | cut -d, -f2), "submissions": $(echo "$counts" | cut -d, -f3), "contests": $(echo "$counts" | cut -d, -f4), "test_suites": $(echo "$counts" | cut -d, -f5)},
  "files": {
    "db.dump": {"sha256": "$db_dump_sha", "bytes": $db_size},
    "testdata.tar.gz": {"sha256": "$testdata_sha", "bytes": $testdata_size}
  },
  "duration_seconds": $((finished - started))
}
EOF

echo "[backup] done in $((finished - started))s: $DIR"
echo "[backup] manifest: $DIR/manifest.json"

if [ "$RETENTION_DAYS" -gt 0 ]; then
  find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -name '20*' -mtime +"$RETENTION_DAYS" -exec rm -rf {} + 2>/dev/null || true
  echo "[backup] pruned backups older than ${RETENTION_DAYS}d"
fi
