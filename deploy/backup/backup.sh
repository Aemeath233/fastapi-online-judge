#!/usr/bin/env bash
# P6-R 备份入口：同一数据库快照的转储与测试数据归档 + 逐文件校验 + 原子发布。
# 实现在 backend/app/backup/create.py；本脚本只负责定位解释器与传递环境变量。
#
# 环境变量：
#   DATABASE_URL             必填，postgresql+psycopg://... 或 postgresql://...
#   TEST_DATA_DIR            测试数据私有卷（默认 backend/data/testdata）
#   BACKUP_ROOT              备份根目录（默认 backups）
#   BACKUP_RETENTION_DAYS    已完成备份的保留天数（默认取 BACKUP_RETENTION_DAYS/配置）
#   BACKUP_STAMP             备份目录名（默认 UTC 时间戳）
#   PYTHON_BIN               可选，显式指定解释器（默认 uv run --frozen --quiet python）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
: "${DATABASE_URL:?需要 DATABASE_URL（postgresql+psycopg://... 或 postgresql://...）}"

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
  echo "[backup] 缺少 python 解释器（可设置 PYTHON_BIN）" >&2
  exit 1
fi

ARGS=(create --backup-root "${BACKUP_ROOT:-backups}")
if [ -n "${BACKUP_RETENTION_DAYS:-}" ]; then
  ARGS+=(--retention-days "$BACKUP_RETENTION_DAYS")
fi
if [ -n "${BACKUP_STAMP:-}" ]; then
  ARGS+=(--stamp "$BACKUP_STAMP")
fi

exec "${PYTHON[@]}" -m app.backup "${ARGS[@]}"
