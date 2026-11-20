#!/usr/bin/env bash
# P6 恢复到新环境：校验清单 -> 恢复数据库 -> 解包测试数据 -> 核对引用。
# 目标数据库需预先创建为空库；目标测试数据目录必须为空，除非 --force。
set -euo pipefail

: "${BACKUP_DIR:?需要 BACKUP_DIR（备份目录，含 manifest.json）}"
: "${TARGET_DATABASE_URL:?需要 TARGET_DATABASE_URL（目标空库）}"
: "${TARGET_TEST_DATA_DIR:?需要 TARGET_TEST_DATA_DIR（目标测试数据目录）}"
FORCE=0
[ "${1:-}" = "--force" ] && FORCE=1

PG_URL="${TARGET_DATABASE_URL/postgresql+psycopg/postgresql}"
MANIFEST="$BACKUP_DIR/manifest.json"

to_local_path() {
  if command -v cygpath >/dev/null 2>&1; then cygpath -u "$1"; else printf '%s' "$1"; fi
}
[ -f "$MANIFEST" ] || {
  echo "缺少备份清单：$MANIFEST" >&2
  exit 1
}

for cmd in pg_restore psql sha256sum tar; do
  command -v "$cmd" >/dev/null 2>&1 || {
    echo "缺少命令：$cmd" >&2
    exit 1
  }
done

PYTHON_BIN="${PYTHON_BIN:-}"
if [ -z "$PYTHON_BIN" ]; then
  if command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN=python3
  elif command -v python >/dev/null 2>&1; then
    PYTHON_BIN=python
  else
    echo "缺少 python3/python（用于解析 manifest.json）" >&2
    exit 1
  fi
fi

echo "[restore] verify checksums"
checksum_file=$(mktemp)
"$PYTHON_BIN" - "$MANIFEST" >"$checksum_file" <<'PY'
import json, sys
sys.stdout.reconfigure(newline="\n")
m = json.load(open(sys.argv[1], encoding="utf-8"))
for name, info in m["files"].items():
    print(f"{info['sha256']}  {name}")
PY
(cd "$BACKUP_DIR" && sha256sum -c "$checksum_file")
rm -f "$(to_local_path "$checksum_file")"

table_count=$(psql "$PG_URL" -At -c "select count(*) from information_schema.tables where table_schema='public'")
if [ "$table_count" != "0" ] && [ "$FORCE" -ne 1 ]; then
  echo "目标库非空（$table_count 张表）；确认覆盖请加 --force" >&2
  exit 1
fi

if [ -d "$TARGET_TEST_DATA_DIR" ] && [ -n "$(ls -A "$TARGET_TEST_DATA_DIR" 2>/dev/null)" ] && [ "$FORCE" -ne 1 ]; then
  echo "目标测试数据目录非空；确认覆盖请加 --force" >&2
  exit 1
fi

started=$(date +%s)
echo "[restore] database <- $BACKUP_DIR/db.dump"
pg_restore --clean --if-exists --no-owner --no-privileges --single-transaction \
  --dbname "$PG_URL" "$BACKUP_DIR/db.dump"

echo "[restore] test data -> $TARGET_TEST_DATA_DIR"
mkdir -p "$TARGET_TEST_DATA_DIR"
TARGET_DATA_LOCAL=$(to_local_path "$TARGET_TEST_DATA_DIR")
ARCHIVE_LOCAL=$(to_local_path "$BACKUP_DIR/testdata.tar.gz")
tar -C "$TARGET_DATA_LOCAL" -xzf "$ARCHIVE_LOCAL" --strip-components=1

echo "[restore] verify references"
counts=$(psql "$PG_URL" -At -F, -c \
  "select (select count(*) from users),(select count(*) from problems),(select count(*) from submissions),(select count(*) from contests),(select count(*) from test_suites)")
echo "[restore] counts users,problems,submissions,contests,test_suites = $counts"

missing=0
while IFS= read -r key; do
  key="${key%$'\r'}"
  [ -z "$key" ] && continue
  if [ ! -d "$TARGET_TEST_DATA_DIR/$key" ]; then
    echo "[restore] 缺失测试集内容目录：$key" >&2
    missing=$((missing + 1))
  fi
done < <(psql "$PG_URL" -At -c "select distinct storage_key from test_suites")
if [ "$missing" -ne 0 ]; then
  echo "[restore] 测试数据引用不完整：缺失 $missing 个" >&2
  exit 1
fi

finished=$(date +%s)
echo "[restore] done in $((finished - started))s"
echo "[restore] next: 清空并重建缓存（app.cli rebuild-rankings / rebuild-contest-standings）"
