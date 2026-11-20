# 运维手册（P6）

本文覆盖判题队列与故障诊断、受限批量重判与审计、数据保留与清理、备份恢复与榜单重建。命令默认在仓库根目录执行；后端命令在 `backend/` 下使用 `uv run --frozen`。

## 1. 进程与依赖

| 进程 | 作用 | 关键依赖 |
| --- | --- | --- |
| API | 认证、提交受理、比赛与榜单读取 | PostgreSQL、Redis |
| Dispatcher | 事务发件箱领取、Celery 投递、租约恢复 | PostgreSQL、Redis/Celery broker |
| Worker | 领取 run、调用 go-judge、发布结果 | PostgreSQL、Redis、go-judge、私有测试数据卷 |
| go-judge | 受限执行与编译缓存 | Linux/cgroup、判题镜像 |

生产检查顺序：`/api/v1/health/live` → `/api/v1/health/ready` → `/admin/judge-health` → `/admin/overview`。

## 2. 日常诊断

### 2.1 管理概览

```bash
curl -sS -b cookies.txt http://127.0.0.1:8000/api/v1/admin/overview | jq
```

关注字段：

- `queue.pending_runs` 持续增长：Worker 未消费或 Dispatcher 未投递。
- `queue.queued_runs` 高且 `oldest_queued_seconds` 变大：broker 不可达、Worker 退出或队列积压。
- `queue.retrying_runs` 高：go-judge 不稳定或测试数据缺失；结合 `internal_error_code`。
- `queue.unpublished_outbox` 高：Dispatcher 未运行或 Redis 投递失败（看 `outbox_events.last_error`）。
- `unacknowledged_system_errors` 高：集中性基础设施故障，按 §3.4 处理。

`GET /admin/judge-runs?state=QUEUED&verdict=SE` 可按状态/结果筛选；`GET /admin/audit-logs` 查看管理写操作。

### 2.2 日志字段

结构化日志统一包含 `request_id`（HTTP 响应头 `X-Request-Id` 同值）、`run_id`、`submission_id`、`attempt`、`outcome`、`error`。判题链路关键事件：

| 事件 | 含义 |
| --- | --- |
| `request` | HTTP 方法、路径、状态、耗时、request_id |
| `outbox_dispatch_failed` / `outbox_claim_superseded` | 投递失败与 claim 被取代 |
| `judge_lease_reclaimed` / `judge_lease_exhausted` | 租约恢复回队 / 最后一次租约耗尽 |
| `judge_requeued` / `judge_infrastructure_exhausted` | 基础设施重试 / 终止为 SE |
| `judge_publish_rejected` | 旧 attempt 或旧代发布被拒 |
| `judge_task_done` | Worker 任务结果（published/skipped/requeued/se/lost） |

日志不打印密码、会话令牌、CSRF、源码、隐藏测试数据或存储路径；诊断错误只保留受限错误码与摘要。

### 2.3 基础指标（从概览与日志推导）

- 受理失败率：`request` 中 4xx/5xx 比例。
- 队列等待：`oldest_queued_seconds`、排队 run 数。
- 判题吞吐：单位时间 `judge_task_done`。
- SE 比例：`recent_system_errors` 与 `judge_infrastructure_exhausted`。
- 重试次数：`retrying_runs` 与 `judge_requeued`。

## 3. 故障处理

### 3.1 go-judge 不可用

1. `GET /admin/judge-health` 确认 `status=unavailable` 与 `error`。
2. 检查 go-judge 容器/主机、鉴权令牌、网络与磁盘。
3. 恢复后等待 Dispatcher 恢复扫描重投；必要时手动触发 Worker 重试。
4. 队列中的 run 会以 `JUDGE_UNAVAILABLE` 回队，达到上限才转 SE；不要提前批量重判。

### 3.2 Redis 重启或消息丢失

1. 提交仍会写入 PostgreSQL 并返回 202（发射箱事务）。
2. Dispatcher 的长期 QUEUED 扫描（默认 60s 阈值）会追加 `dispatch_seq` 重投。
3. 缓存代次丢失后首次读榜回源数据库并生成新代次；旧代键不会被复用。
4. 检查 `outbox_events` 中 `published_at IS NULL` 的积压与 `attempt_count`。

### 3.3 Worker 退出

1. 租约过期后 Dispatcher 执行 `recover_once`：清理该 run 逐点结果、回队并追加事件。
2. 若 `attempt_count` 已达上限，写 `FINISHED/SE/LEASE_EXHAUSTED` 并刷新比赛榜。
3. 恢复 Worker 后确认 `judge_lease_reclaimed` 与新的 `judge_task_done`。

### 3.4 SE 突增

1. `/admin/overview` 查看 `recent_system_errors` 的错误码分布。
2. 集中为 `JUDGE_UNAVAILABLE`/`LEASE_EXHAUSTED`：按 3.1/3.3 处理。
3. 单题集中：检查测试集引用与存储卷可读性。
4. 处理后用 `POST /admin/judge-runs/{id}/acknowledge-system-error` 逐条确认；榜单保留原始 verdict，仅减少未确认数。
5. 需要重跑时使用单次或批量重判（§4）。

### 3.5 队列积压

1. 确认 Dispatcher 存活与 broker 连通。
2. 检查 Worker 并发与 go-judge 并行槽；不要超过内存/CPU 容量。
3. 观察 `oldest_queued_seconds` 是否下降；必要时临时提高 Worker 数量（同队列）。
4. 积压期间避免批量重判制造更多任务。

## 4. 受限批量重判与审计

```bash
curl -sS -b cookies.txt -H "X-CSRF-Token: $CSRF" -H "Idempotency-Key: $(uuidgen)" \
  -H 'Content-Type: application/json' \
  -d '{"submission_ids":["101","102"],"reason":"数据包修复后重跑"}' \
  http://127.0.0.1:8000/api/v1/admin/rejudge-batches | jq
```

- 单次上限 `BATCH_REJUDGE_MAX_ITEMS`（默认 50），分钟级限流 `BATCH_REJUDGE_PER_MINUTE`（默认 10）。
- 响应逐项给出 `accepted/failed`、新 `generation/run_id` 或 `error_code`；`GET /admin/rejudge-batches/{id}` 查询结果。
- 同 `(admin, rejudge.batch, key)` 同哈希重放返回原响应；异哈希 409。
- 批次、逐项结果与审计同事务提交；审计动作 `rejudge.batch` 与逐项 `submission.rejudge.batch`。
- 单项重判仍走 `POST /admin/submissions/{id}/rejudge`。

## 5. 榜单重建

```bash
# CLI（推荐在维护窗口执行）
uv run --frozen python -m app.cli rebuild-rankings
uv run --frozen python -m app.cli rebuild-contest-standings <contest_id>

# 管理 API
curl -sS -b cookies.txt -X POST -H "X-CSRF-Token: $CSRF" \
  http://127.0.0.1:8000/api/v1/admin/rankings/practice/rebuild
curl -sS -b cookies.txt -X POST -H "X-CSRF-Token: $CSRF" \
  http://127.0.0.1:8000/api/v1/admin/contests/<id>/standings/rebuild
```

两者均从 PostgreSQL 事实重算，先取缓存代次再建立一致快照，写入前复核代次；可重复执行。

## 6. 数据保留与清理

```bash
# 只统计
uv run --frozen python -m app.cli cleanup --dry-run
# 清理过期会话、超期编译日志与审计记录（保留期见配置）
uv run --frozen python -m app.cli cleanup
# 回收临时上传/解压目录、无引用的测试集与内容目录
uv run --frozen python -m app.cli gc-test-data --dry-run
uv run --frozen python -m app.cli gc-test-data
```

| 配置 | 默认 | 作用 |
| --- | --- | --- |
| `AUDIT_RETENTION_DAYS` | 180 | 审计记录保留 |
| `JUDGE_LOG_RETENTION_DAYS` | 30 | 编译日志保留（超期清空并标记截断） |
| `SESSION_RETENTION_DAYS` | 30 | 过期会话清理 |
| `ORPHAN_GRACE_HOURS` | 24 | 孤立测试数据宽限 |
| `BACKUP_RETENTION_DAYS` | 14 | 备份目录保留 |

go-judge 编译缓存由沙箱 TTL 清理；应用不直接删除沙箱文件。

## 7. 备份与恢复

### 7.1 备份

```bash
export DATABASE_URL='postgresql+psycopg://oj:***@127.0.0.1:5432/oj'
export TEST_DATA_DIR='/srv/oj/testdata'
export BACKUP_ROOT='/srv/oj/backups'
export BACKUP_RETENTION_DAYS=14
bash deploy/backup/backup.sh
```

产物：`db.dump`（`pg_dump -Fc`）、`testdata.tar.gz`、`manifest.json`（SHA256、字节数、alembic 版本、git commit、表计数、耗时）。备份前检查数据库可达与测试数据目录存在；备份后可另存到异机/对象存储。

### 7.2 恢复到新环境

```bash
# 1) 新环境创建空库（示例）
createdb -h 127.0.0.1 -U oj oj_restored
# 2) 恢复
export BACKUP_DIR='/srv/oj/backups/20261120T041500Z'
export TARGET_DATABASE_URL='postgresql+psycopg://oj:***@127.0.0.1:5432/oj_restored'
export TARGET_TEST_DATA_DIR='/srv/oj-restored/testdata'
bash deploy/backup/restore.sh
```

脚本会校验清单 SHA256、检查目标库为空（非空需 `--force`）、`pg_restore --single-transaction`、解包测试数据、核对 `test_suites.storage_key` 对应内容目录存在。恢复后：

```bash
DATABASE_URL="$TARGET_DATABASE_URL" TEST_DATA_DIR="$TARGET_TEST_DATA_DIR" \
  uv run --frozen python -m app.cli rebuild-rankings
DATABASE_URL="$TARGET_DATABASE_URL" TEST_DATA_DIR="$TARGET_TEST_DATA_DIR" \
  uv run --frozen python -m app.cli rebuild-contest-standings <contest_id>
```

### 7.3 目标与实测

- 初始目标：RPO 24 小时、RTO 4 小时。
- 单机全量备份的 RPO 取决于备份频率；建议每日至少一次，重要变更前额外备份。
- 恢复耗时受数据库大小、测试数据体积与磁盘影响。

**2026-11-20 演练实测**（隔离 PostgreSQL 17.6 + Redis 7.4，Windows 本机；数据集：2 用户、1 题、1 测试集、1 场比赛、1 条 AC 提交）：

| 步骤 | 命令/结果 | 耗时 |
| --- | --- | --- |
| 备份 | `backup.sh`：db.dump 81,147 B、testdata.tar.gz 448 B，清单校验通过 | 1 s |
| 恢复 | `restore.sh`：校验 SHA256、`pg_restore --single-transaction`、解包、核对 `storage_key` | 1 s（命令墙钟 2.7 s） |
| 榜单重建 | `rebuild-rankings` / `rebuild-contest-standings 1` | 各 1.9 s |
| 恢复后 API 验证 | 题目、比赛、提交详情、源码、比赛榜均 200；提交 AC、榜单 solved=1 | 0.34 s |

本次数据集很小，RTO 约数秒；实际 RTO 按数据库/测试数据体积与磁盘吞吐估算。单机备份频率决定 RPO（建议每日至少一次，重要变更前额外备份）。

## 8. 变更记录

- 2026-11-20：P6 初版；管理概览、审计、批量重判、榜单重建、清理与备份恢复脚本。
