#!/usr/bin/env bash
# P6-R 恢复入口：清单校验 -> 隔离解包与逐文件校验（依据转储中的数据库事实）
# -> 目标库单事务恢复 -> 文件发布 -> 引用核对。
# 实现在 backend/app/backup/restore.py；本脚本只负责定位解释器与传递环境变量。
#
# 环境变量：
#   BACKUP_DIR               必填，含 manifest.json 的备份目录
#   TARGET_DATABASE_URL      必填，目标空库（非空需 --force）
#   TARGET_TEST_DATA_DIR     必填，目标测试数据目录（非空需 --force）
#   PYTHON_BIN               可选，显式指定解释器（默认 uv run --frozen --quiet python）
#
# --force：覆盖非空目标；先在隔离暂存区完成全部校验，校验失败不改动目标。
# 失败后同一目标可按状态文件（<TARGET_TEST_DATA_DIR>.restore-state.json）重试。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
: "${BACKUP_DIR:?需要 BACKUP_DIR（备份目录，含 manifest.json）}"
: "${TARGET_DATABASE_URL:?需要 TARGET_DATABASE_URL（目标空库）}"
: "${TARGET_TEST_DATA_DIR:?需要 TARGET_TEST_DATA_DIR（目标测试数据目录）}"

FORCE=0
for arg in "$@"; do
  case "$arg" in
    --force) FORCE=1 ;;
    -h | --help)
      sed -n '2,16p' "${BASH_SOURCE[0]}"
      exit 0
      ;;
    *)
      echo "[restore] 未知参数：$arg" >&2
      exit 2
      ;;
  esac
done

cd "$ROOT/backend"

if [ -n "${PYTHON_BIN:-}" ]; then
  read -r -a PYTHON <<<"$PYTHON_BIN"
elif command -v uv >/dev/null 2>&1; then
  PYTHON=(uv run --frozen --quiet python)
elif [ -x .venv/bin/python ]; then
  PYTHON=(.venv/bin/python)
elif [ -x .venv/Scripts/python.exe ]; then
  PYTHON=(.venv/Scripts/python.exe)
elif command -v python3 >/dev/null 2>&1; then
  PYTHON=(python3)
elif command -v python >/dev/null 2>&1; then
  PYTHON=(python)
else
  echo "[restore] 缺少 python 解释器（可设置 PYTHON_BIN）" >&2
  exit 1
fi

ARGS=(
  restore
  --backup-dir "$BACKUP_DIR"
  --target-database-url "$TARGET_DATABASE_URL"
  --target-test-data-dir "$TARGET_TEST_DATA_DIR"
)
if [ "$FORCE" -eq 1 ]; then
  ARGS+=(--force)
fi

exec "${PYTHON[@]}" -m app.backup "${ARGS[@]}"
