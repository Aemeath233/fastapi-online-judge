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

入口不变：`deploy/backup/backup.sh` 与 `deploy/backup/restore.sh`。P6-R 起脚本委托
`backend/app/backup/`（`python -m app.backup create|restore`），由它复用仓库的
`storage_write_lock`、配置与存储路径语义；脚本只负责定位解释器（`PYTHON_BIN`，
默认 `uv run --frozen python`）与传递环境变量。需要 PostgreSQL 客户端
（`pg_dump`/`pg_restore`/`psql`/`pg_isready`）在 `PATH` 中，且备份机可读私有测试数据卷。

### 7.1 备份（同一快照 + 逐文件校验）

```bash
export DATABASE_URL='postgresql+psycopg://oj:***@127.0.0.1:5432/oj'
export TEST_DATA_DIR='/srv/oj/testdata'
export BACKUP_ROOT='/srv/oj/backups'
export BACKUP_RETENTION_DAYS=14
export BACKUP_STAMP=20261121T041350Z          # 可选；默认 UTC 时间戳
bash deploy/backup/backup.sh
```

执行顺序（`app/backup/create.py`）：

1. 先取 `storage_write_lock`（PostgreSQL 会话级 advisory lock，命名空间
   `STORAGE_LOCK_NAMESPACE`）。GC、内容落位与发布使用同一把锁，因此备份期间测试数据
   不会被删除或替换；备份自身再用 `pg_try_advisory_lock` 串行化，第二个备份立即失败。
2. 在 `REPEATABLE READ READ ONLY` 事务中 `pg_export_snapshot()`，同一事务内查询表计数、
   `alembic_version`、`test_suites` 与 `test_cases`；`pg_dump --snapshot=<id>` 用**同一
   快照**导出。事务在转储与查询期间保持打开；连接中断即整轮失败。
3. 按 `test_cases` 逐条核对测试数据卷中的输入与答案：存在、普通文件（拒绝符号链接）、
   字节数与 SHA256 一致；合法零字节文件按 0 字节与空内容哈希处理。套件目录与
   `manifest.json` 存在只是第一步。内容目录按哈希去重，多个测试集行可共用同一
   `storage_key`，计数按套件 ID。
4. 只归档快照引用的内容目录（含草稿套件），随后重新读取归档逐成员核对集合、字节数与
   SHA256；全部通过后才把 `manifest.json` 写入暂存目录。
5. 一次 `os.replace` 把暂存目录发布为 `$BACKUP_ROOT/<stamp>`；失败时留在
   `.incomplete-<stamp>-*` 并写 `FAILED.json`（阶段、脱敏原因），历史完成目录不受影响。
   保留清理只删除**归属可验证**且到期的完成备份：目录名形如时间戳、真实路径就在
   备份根下、清单为 v2 且 `tool.name == "app.backup"`、两个产物都是普通文件且字节数
   与清单一致。清单里的 `sha256` 必须是**字符串**并完整匹配 64 位小写十六进制；
   尾随换行、大写、长度不符或非字符串一律视为坏清单。`.incomplete-*`、v1/自定义目录、
   清单损坏、缺 SHA256、非法 SHA256、非 UTF-8 清单、产物缺失、符号链接或目录联接、
   以及本次发布目录一律保留；`BACKUP_RETENTION_DAYS` 为零或负值时不清理。坏清单只
   影响该目录的清理资格，不会让已经发布的备份命令失败。

产物（`format_version: 2`）：

| 文件 | 内容 |
| --- | --- |
| `db.dump` | `pg_dump -Fc`，来自导出快照 |
| `testdata.tar.gz` | `testdata/<storage_key>/...`，仅快照引用的内容目录 |
| `manifest.json` | 快照方式、安全目标标识（host/port/database）、`alembic_version`、git commit、表计数、逐测试点 `{storage_key, case_key, kind, path, bytes, sha256}`、产物 SHA256/字节数、耗时 |

清单不含连接串、用户名或密码；v1 清单仍可被恢复读取（逐文件校验改以转储事实为准）。

### 7.2 恢复到新环境（先校验、后落地）

```bash
# 1) 新环境创建空库（示例）；恢复角色需要 CREATEDB 以便建立一次性校验库
createdb -h 127.0.0.1 -U oj oj_restored
# 2) 恢复
export BACKUP_DIR='/srv/oj/backups/20261121T041350Z'
export TARGET_DATABASE_URL='postgresql+psycopg://oj:***@127.0.0.1:5432/oj_restored'
export TARGET_TEST_DATA_DIR='/srv/oj-restored/testdata'
bash deploy/backup/restore.sh
```

阶段（状态写入 `<TARGET_TEST_DATA_DIR>.restore-state.json`，只前进不回退）：

| 阶段 | 动作 | 失败后目标状态 |
| --- | --- | --- |
| `manifest` | 清单结构、两个产物的字节数与 SHA256 | 未改动 |
| `extract` | 解包到目标同卷的隔离暂存目录；只接受普通文件/目录，拒绝绝对路径、`..`、链接与重复成员 | 未改动 |
| `verify` | 把转储恢复到一次性暂存库，按 `test_suites`/`test_cases` 逐文件核对字节数与 SHA256（v2 清单的逐文件元数据再交叉核对）；校验库随后 `DROP ... WITH (FORCE)` | 未改动 |
| `precheck` | 目标库为空（`public` 表数为 0）且目标目录为空 | 未改动 |
| `verified` | 本次尝试的身份与阶段落盘，并立即回读核对 | 未改动 |
| `database_restored` | `pg_restore` 生成 SQL，`psql -1` 单事务恢复并在**同一事务**写入 `public.oj_restore_marker` | 整库事务回滚，目标库不变 |
| `files_published` | 暂存目录写入尝试标记后同卷原子改名；`--force` 时旧目录改名为 `<dir>.replaced-*` 保留 | 数据库已恢复，目录未发布 |
| `complete` | 用目标库事实复核业务计数、迁移版本与逐文件完整性 | — |

#### 7.2.1 状态身份、断点与 `--force`

状态文件 `state_version: 2` 绑定三件事：**备份身份**（`db.dump` 与 `testdata.tar.gz`
的已验 SHA256）、**目标身份**（`host:port/database` 与解析后的数据目录）、**本次恢复
尝试**（随机 UUID）。只有三者都匹配才继承阶段；P6-R 首版（v1）状态没有尝试身份，
一律按安全路径处理。

断点证据：

- 数据库恢复与 `oj_restore_marker` 在同一事务提交。重试时读取标记，只有 `attempt_id`
  与状态文件一致才跳过写库；表数、迁移版本或文件哈希相同**不**作为数据库身份证据。
- 文件发布前把 `.oj-restore-attempt` 写入暂存目录，随原子改名一起进入目标目录。状态
  停在 `database_restored` 时，只有该文件的 `attempt_id` 一致才跳过发布。
- 标记的读写边界：`oj_restore_marker` 由恢复工具创建/替换（每次恢复只保留一行），
  应用从不读取；它可能随之后的备份进入转储，但旧行不会被当成当前尝试的证据。
  `.oj-restore-attempt` 只在恢复流程读取，不进入测试数据归档；验收后可删除，删除后
  再遇到中断只能按 `--force` 重做。

| 中断位置 | 重试行为 |
| --- | --- |
| 数据库写入前或事务回滚 | 空目标可正常重试；任何非空目标仍走覆盖保护 |
| 数据库已提交、`database_restored` 未落盘 | 凭同一尝试的标记跳过写库并继续发布（`resumed from stage=database_restored`） |
| 目录已原子发布、`files_published` 未落盘 | 凭目录标记跳过改名（`resumed from stage=files_published`），不重复覆盖 |
| 状态或标记身份不符、无法核实 | 不继承阶段，按目标是否非空判断；需要覆盖时 `--force` |
| 已完成同一备份 | 拒绝；重做加 `--force` |

`--force` 语义：

- 总是开始**新的尝试**（新的 UUID），不继承任何旧阶段；允许非空目标库
  （`pg_restore --clean --if-exists`）与非空数据目录（旧目录改名保留）。
- 清单、解包与逐文件校验仍在改动目标之前完成；校验失败不会触碰目标。
- 新尝试在执行到 `verified` 之前不写状态文件，因此“写库前失败”不会把旧尝试的进度
  挂到新备份名下。
- 覆盖授权只在同一尝试内有效：`--force` 尝试记录被覆盖目录的**文件系统身份**
  （`overwrite_dir = {kind: "fs-object", device, inode}`；`device`/`inode` 即
  `st_dev`/`st_ino`，Windows 上对应卷序列号与文件索引）。若数据库已提交而状态停在
  `verified`，普通重试必须同时满足「数据库标记属于同一尝试」与「当前目录身份等于
  授权身份」，才继续发布并把旧目录改名为 `<dir>.replaced-*` 保留；改名前再次核对
  身份，数据库标记的 `attempt_id` 与 `restored_at` 保持不变。
- 若重试前目录已被移走或替换（即使顶层文件同名、同大小，只要不是同一个目录对象），
  或状态中保存的是旧版 `tree:`/`attempt:` 字符串摘要、身份读取失败、文件系统不提供
  稳定的 `st_dev`/`st_ino`，都不授权自动替换，仍按非空保护拒绝；需要覆盖时重新
  `--force`。首次 `--force` 无法取得目录身份时会直接拒绝登记授权，并提示先手工
  移走目标目录。

无法核实的状态如何继续：确认目标库与目录确实是要保留的数据时，不要重试；确实要覆盖
时显式加 `--force`，并按保留期清理 `<dir>.replaced-*`。不要手工改写状态文件来跳过阶段。

恢复后的缓存重建显式指向恢复环境（不要复用生产 Redis）：

```bash
export DATABASE_URL="$TARGET_DATABASE_URL"
export TEST_DATA_DIR="$TARGET_TEST_DATA_DIR"
export REDIS_URL='redis://127.0.0.1:6379/9'      # 隔离实例或独立 DB
uv run --frozen python -m app.cli rebuild-rankings
uv run --frozen python -m app.cli rebuild-contest-standings <contest_id>
```

`rebuild-rankings` / `rebuild-contest-standings` 会覆盖对应缓存；恢复环境的 Redis 必须
独立（演练使用 `127.0.0.1:16379/9`）。历史提交的重判走管理入口或
`submission_service.create_rejudge_run`，生成 `generation+1` 且沿用原
`problem_version_id`。

### 7.3 凭据处理

- 连接参数解析后以 `-h/-p/-U/-d` 传参，密码只通过子进程的 `PGPASSWORD` 环境变量传递，
  不出现在命令行、清单或交付日志。
- 子进程 stdout/stderr 在进入异常或输出前统一替换密码（含 URL 编码形式）与完整连接串；
  失败信息保留阶段名与 `host:port/database` 短标识，便于定位。
- 备份产物包含源码与私有测试数据，备份根目录与文件权限按现有运维要求限制。

### 7.4 目标与实测

- 初始目标：RPO 24 小时、RTO 4 小时。
- 单机全量备份的 RPO 取决于备份频率；建议每日至少一次，重要变更前额外备份。
- 恢复耗时受数据库大小、测试数据体积与磁盘影响；`verify` 阶段需要额外一次数据库恢复
  与逐文件哈希，时间约为目标库恢复的 1–2 倍。

**2026-11-21 演练**（隔离 PostgreSQL 17.6 + Redis 7.4，Windows 本机；数据集：3 用户、
2 题、2 测试集（4 测试点、含 1 个零字节答案）、1 场比赛、3 条提交，源库 2 个内容目录）：

| 步骤 | 命令与结果 | 耗时 |
| --- | --- | --- |
| 备份 | `backup.sh`：`db.dump` 81,973 B、`testdata.tar.gz` 803 B；manifest 计数 3/2/3/1/2/4，逐文件 8 条校验通过 | 0.65 s（墙钟 1.98 s） |
| 恢复 | `restore.sh` 到新库 `oj_p6r_rehearsal_restored` + 新目录：校验、暂存库核对、单事务恢复（含标记）、发布、复核全部通过 | 3.29 s（墙钟 4.68 s） |
| 榜单重建 | `rebuild_practice_cache` 2 条、`rebuild_contest_standings` 2 条，与源库 entries 完全一致 | 含于下行的 0.24 s |
| 恢复后读取 | 题目 slug/标题、3 条提交源码、比赛榜 entries 与源库逐字段一致 | 0.24 s（墙钟 1.60 s） |
| 同版本重判 | 恢复库历史提交创建 `generation 2`，`problem_version_id` 与提交绑定版本一致，状态 `QUEUED` | 含于上方 |
| 坏备份 | 缺测试点文件的归档（SHA256 自洽）：exit 1，`stage=verify`，目标库 0 张表、目标目录未创建 | 3.22 s |
| 安全重试 | 同一空目标换正常备份：exit 0，3 用户/2 题/3 提交/2 套件/4 测试点 | 2.25 s（墙钟 3.59 s） |

**2026-11-21 P6-R 收尾复跑**（同一数据集，`psql -1` + 标记路径）：恢复到
`oj_p6r_r2_restored` 内部 2.46 s（墙钟 3.70 s）；`public.oj_restore_marker` 与
`.oj-restore-attempt` 的尝试标识一致，业务计数与逐文件校验通过。R6 状态串用、R7
提交后断点与 R8 保留清理由 `tests/test_p6r_backup.py` 的失败注入复跑。

**2026-11-21 边界补修**：在无本工具标记的目标目录上验证 `--force` 覆盖授权——数据库
提交后中断，把原目录整体移走并放入顶层同名同大小的复制件（顶层文件内容不同）：普通重试
exit 1（`目标测试数据目录与原覆盖授权不符`），复制件、被移走的原目录与数据库标记均
未改变；原目录未被替换时普通重试 exit 0（`resumed from stage=database_restored`），
`attempt_id` 与 `restored_at` 不变。含「64 位合法 SHA256 + 尾随换行」清单的过期目录
在真实 `backup.sh` 后仍保留，新备份正常发布且只清理正常的过期备份。

数据集很小，RTO 为秒级仅证明流程；正式环境按数据库与测试数据体积、磁盘吞吐和
`verify` 阶段的额外恢复估算。备份与恢复的失败注入、并发 GC 互斥、`--force` 覆盖与
凭据脱敏由 `backend/tests/test_p6r_backup.py` 在目标栈复跑。

### 7.5 已知限制

- 备份需要 `uv`/Python 运行环境与 PostgreSQL 客户端；备份机必须能读私有测试数据卷，
  且与数据库使用同一 `STORAGE_LOCK_NAMESPACE`（否则无法与 GC 互斥）。
- 恢复的 `verify` 阶段需要目标角色具备 `CREATEDB`（创建一次性校验库）；`database`
  阶段需要目标库 `public` 模式的 CREATE 权限（写恢复标记表）。若不允许，应调整角色
  权限而不是跳过校验或标记。
- 临时空间：`verify` 会建一次性库，`database` 阶段在暂存目录生成 `restore.sql`
  （文本体积与数据库相当）并保留解包后的测试数据；成功后才删除。失败时暂存目录
  留在 `<dir>.oj-restore-*`，排查后按保留要求清理。
- 恢复同时锁定目标库和目标目录。第二个恢复与任一目标重合即在预检失败，`--force` 也遵守此限制。
  同库锁使用 PostgreSQL advisory lock，另有事务锁防止恢复主进程退出后，仍在执行的 `psql` 与重试并发写库。
  目录锁放在目标的父目录，各容器必须挂载同一父目录并使用支持文件锁的文件系统。
  `.oj-restore-*.lock` 是可复用的锁文件，恢复期间不得删除。进程退出后系统释放锁。
  旧版恢复脚本与手工导入不会加入该互斥协议。
- 覆盖授权依赖文件系统提供稳定的 `st_dev`/`st_ino`（Windows 为卷序列号与文件索引）。
  网络盘或特殊文件系统若返回 0，首次 `--force` 会被拒绝登记授权，需要先手工移走
  目标目录。该身份只证明“同一个目录对象”，不校验目录内容本身。
- 归档与数据库均未加密；备份根目录的访问控制由部署环境负责。

## 8. 变更记录

- 2026-11-20：P6 初版；管理概览、审计、批量重判、榜单重建、清理与备份恢复脚本。
- 2026-11-21：P6-R；备份改为同一快照（`storage_write_lock` + `pg_export_snapshot` + `pg_dump --snapshot`），逐测试点校验与原子发布；恢复改为隔离解包、暂存库核对、阶段状态与同目标重试；脚本输出与清单去除凭据；批量重判改为先幂等后限流并校验正 bigint 编号。
- 2026-11-21：P6-R 收尾；恢复状态绑定备份/目标/尝试，数据库恢复与 `oj_restore_marker` 同事务提交，发布目录写 `.oj-restore-attempt`，按真实完成边界续跑；备份保留清理只处理归属可验证且到期的完成备份。
- 2026-11-21：P6-R 边界补修；覆盖授权改绑目录的文件系统身份（`st_dev`+`st_ino`）并在改名前复核，旧版顶层摘要不再授权；清单 SHA256 严格要求字符串 + 完整 64 位小写十六进制（拒绝尾随换行）。

## 9. 邮件账号运维

1. 先备份并执行 `alembic upgrade head`。迁移 `0006_email_accounts` 向用户表新增可空邮箱字段，旧账号可以直接登录。回退时保持数据库迁移或用迁移前备份恢复。降级会删除新绑定的邮箱和待发验证码。
2. 生产 API 实例共享随机的 `EMAIL_CODE_SECRET`（至少 32 字符），可用 `python -c "import secrets; print(secrets.token_hex(32))"` 生成。管理员登录后从「管理 → 系统设置」填写服务商提供的服务器、端口、加密方式和发件人。后台支持公网 SMTP 的 465、587、2525 端口，以及 STARTTLS 或 TLS。保存即生效，随后发送测试邮件，并到收件箱确认实际投递。
3. 查看 `GET /api/v1/auth/email/status` 的两个配置字段。生产 `verification_required` 为 true。`available` 为 true 表示配置足以接收发码请求。再用获授权的测试邮箱验证实际到达、注册及找回。
4. 发码返回 202 后，API 进程从 PostgreSQL 领取待发邮件。多进程共享领取状态，临时失败最多投递三次，间隔约 45 秒，过期后停止。SMTP 已接收但 API 未记录成功时，重试可能收到内容相同的邮件。超过一天的过期挑战由邮件循环清理。
5. 收信异常先查 API 日志中的 `email_delivery_failed` 和 `email_queue_unavailable`，再查邮件供应商的投递事件。验证码、邮箱、SMTP 错误正文和凭据均不用于诊断日志。Redis 不可用时发码和验码返回 503，避免限流失效。

尚未在后台保存时，从 `SMTP_HOST`、`SMTP_PORT`、`SMTP_SECURITY`、`SMTP_FROM`、`SMTP_USERNAME` 和 `SMTP_PASSWORD` 加载环境配置。内网 SMTP 中继继续使用环境配置。开发环境可通过 `SMTP_SECURITY=plain` 连接本机无认证捕获器。后台保存的配置优先，授权码加密入库，读取时只显示是否已设置。

更换 `EMAIL_CODE_SECRET` 后，旧验证码失效，需重新发送。已有数据库邮件配置也需由管理员重新保存并填写授权码。数据库备份含账号邮箱、未清理的挑战和加密邮件配置，按私有备份权限管理；部署密钥应单独保管。恢复演练请勿向恢复实例提供正式的 `EMAIL_CODE_SECRET`。切换到正式环境前确认不会投递恢复快照中的待发邮件。
