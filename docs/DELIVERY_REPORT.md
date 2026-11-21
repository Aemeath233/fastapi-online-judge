# P7 联调、压测与交付报告

- 验收日期：2026-11-21
- 源码基线：`b88e50e`（P6-R 独立复核通过）；P7 变更以本次提交交付（父提交 `b88e50e`）
- 报告范围：A8.1 最终闭环、A8.2 压测方法、A8.3 交付模板
- 结论：**本地同源闭环、权限边界、备份恢复与队列恢复已实测通过；真实 go-judge 沙箱与 Nginx 容器运行环境本轮不可用，属于上线阻断待验项。**

## 1. 环境与版本

| 项目 | 实测值 | 备注 |
| --- | --- | --- |
| 主机 | Windows 10 IoT Enterprise LTSC 19044，AMD Ryzen 9 7940H（8C/16T），15.2 GiB | 单机开发环境 |
| Python | 3.12.13（`backend/.venv`） | `uv 0.11.19`，`uv lock --check` 通过 |
| Node / pnpm | v22.22.2 / 10.34.7 | `pnpm install --frozen-lockfile` 通过 |
| PostgreSQL | 17.6（本机独立实例，测试端口 15432 / 联调端口 5432） | 非 Docker；WSL2 被安全策略拦截 |
| Redis | 7.4.0（本机独立实例，16379） | Celery broker/result 分别 DB 1/2 |
| FastAPI | 0.162.0 | 锁文件 `backend/uv.lock` |
| SQLAlchemy / Alembic | 2.1.8 / 1.20.1 | 迁移 head `0005_ops` |
| Vue / Vite | 3.5.45 / 8.3.6 | 生产构建 6.0 MiB（Monaco 体积告警仍在） |
| go-judge | v1.14.0（镜像定义） | **未运行**：5050 不可达 |
| 判题工具链 | Ubuntu 24.04 + g++ 13.3.0 + Python 3.12.3（Dockerfile 定义） | 镜像未构建，无 digest |
| Nginx | 1.27（配置与镜像定义） | **未运行**：本机无 Nginx/Docker |

WSL2 / Docker 在本轮被安全策略阻止（`wsl.exe`、`docker` 均不可用），因此未使用 `deploy/compose.dev.yml`、`compose.test.yml` 与 go-judge 容器；数据库、Redis 使用同版本独立实例替代。独立复核记录中 WSL2 Compose 可用，与本轮执行环境不同。

## 2. 数据规模

在空数据库 `oj_p7` 上执行 5 个迁移，导入演示题与管理/普通账号后，压测数据规模：

| 数据 | 数量 |
| --- | --- |
| 用户 | 100（1 管理员 + 3 演示账号 + 96 压测账号） |
| 题目 / 版本 | 1003 / 1003（1000 道压测题 + 演示题 + P7 E2E 题 + 私有题） |
| 提交 / 判题运行 | 10,004 / 10,006 |
| 比赛 | 1（P7 联调赛，1 题） |
| 测试集 / 测试点 | 2 / 4（演示与 E2E 数据包去重后） |
| 数据库备份 | `db.dump` 902,136 B；`testdata.tar.gz` 604 B；总计 906 KB |

1000 道压测题按 3 种难度循环，每道 1 个已发布版本、无测试集；10,000 条提交按 70% AC / 20% WA / 10% TLE 生成，绑定版本与语言环境，用于列表、个人页和榜单查询。

## 3. A8.1 最终闭环

| 验收项 | 结果 | 证据 |
| --- | --- | --- |
| 干净仓库 + 空库启动 | ✅ 本地通过 | 空库 `oj_p7` → `alembic upgrade head`（5 个迁移）→ `seed-demo` → 创建管理员/用户 → `python -m app`；`/health/live` 200、`/health/ready` 200（database/redis true） |
| 本地同源入口 | ✅ 通过（Vite preview） | `pnpm build` 后 `vite preview` :8080，`/api` 代理到 :8000；真实 API 经同源入口完成登录、报名、提交、榜单、管理操作。Nginx 运行未验，见 §8 |
| 数据库升级与应用重启 | ✅ 通过 | 已有数据上 `alembic upgrade head` 为 no-op；API 多次重启后计数/业务行不变；Worker 停止后重启，3 条 QUEUED 全部完成（§5） |
| 后端检查与测试 | ✅ 通过 | `pytest -q tests tests_unit` → **345 passed、27 skipped，596.81 s**；Ruff、格式（107 文件）、mypy（74 源文件）通过；`bash -n` 通过 |
| 前端检查与构建 | ✅ 通过 | `pnpm test` 56 passed；`pnpm type-check` 通过；`pnpm build` 成功（Monaco chunk 告警） |
| 浏览器 E2E | ✅ 通过 | Playwright + 本机 Chrome，经生产构建同源入口完成用户与管理员闭环（§4） |
| 真实沙箱测试与故障注入 | ⚠️ 部分 | 真实沙箱被环境阻断：`OJ_REAL_JUDGE=1` 首个用例 `JudgeUnavailable: All connection attempts failed`；常规运行 27 项真实沙箱用例 skip。Worker 重启、队列积压、缓存清空、备份恢复已实测（§5、§7） |
| 已知限制与阻断项 | ✅ 已记录 | §8 |

### 浏览器 E2E 步骤

用户（alice）：

1. `/login` 输入账号密码，跳转首页，导航显示登录态。
2. `/contests/1` 报名成功（`已报名`），比赛处于进行中。
3. 打开题 A，Monaco 输入 C++17 A+B，点击提交，跳转 `/contests/1/submissions/1`；详情显示 `待评测 / 排队中`，测试点表显示等待结果。
4. `/contests/1/standings` 显示 Alice、待判 1、通过 0，临时榜标记正确。

管理员（admin）：

1. `/admin/ops` 对提交 1 发起批量重判，结果表显示 `accepted`、generation 3；数据库确认新 run 为 QUEUED。
2. `/admin/problems` 新建题目 `P7 管理员建题`（公开），填写题面/输入输出/样例，上传 `.zip` 数据包，保存草稿并发布；公开题库列表可见该题。

截图保存在执行机临时目录（`p7-submission.png`、`p7-standings.png`、`p7-admin-ops.png`、`p7-admin-problem.png`、`p7-problems.png`），未纳入仓库。

## 4. API 与容量实测

### 4.1 读取与提交受理

100 个虚拟会话（真实账号轮换，含管理员/普通用户）混合请求题库列表、题目筛选、`/auth/me`、个人页、比赛榜、提交列表；提交阶段 20 次/秒持续 30 秒。

| 场景 | 请求数 | 状态码 | p50 | p95 | p99 | 吞吐 |
| --- | --- | --- | --- | --- | --- | --- |
| 50 并发读取（修复后） | 5,911 / 30 s | 全部 200 | 177.4 ms | **377.6 ms** | 641.7 ms | 197 req/s |
| 100 并发读取（修复后） | 5,859 / 30 s | 全部 200 | 412.2 ms | **929.6 ms** | 1,322.2 ms | 195 req/s |
| 提交受理（20/s × 30 s） | 600 | 600 × 202，0 × 429/5xx | 18.3 ms | **21.2 ms** | 26.7 ms | 20.0 提交/s |
| 100 并发读取（优化前） | 176 / 30 s | 126 × 200、49 × 超时、1 × 500 | 28,829 ms | 30,251 ms | 30,311 ms | — |

首轮读取失败原因：SQLAlchemy 默认连接池 5 + 10 溢出，100 并发下 30 s 池等待超时并返回 500。修复为可配置 `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` / `DB_POOL_TIMEOUT_SECONDS`，压测使用 40 + 20；随后发现提交列表逐行 N+1（每行 6 次查询），改为批量取用户/题目/语言/有效运行/比赛标号后，单请求 20 行从 ~74 ms 降至 ~29 ms。

**容量结论**：单 Windows 进程 API 约 195 req/s 封顶；50 并发 p95 达标（<500 ms），100 并发 p95 930 ms 未达标。生产建议 Linux 多 worker + 连接池按 `max_connections` 调优；本轮未验证多进程。

### 4.2 判题容量

**未测得**。go-judge 未运行，Worker 调用返回 `JUDGE_UNAVAILABLE`，按 3 次尝试后转 `SE`。无真实队列等待、执行耗时与判题吞吐数据；不以合成 SE 数据代替。

### 4.3 缓存与榜单

| 操作 | 结果 |
| --- | --- |
| 清空 Redis DB0 后首次练习榜 | 38.7 ms（回源数据库并写缓存） |
| 同一榜单缓存命中 | 3.3 ms |
| `rebuild-rankings`（99 条，恢复库） | 1.71 s |
| `rebuild-contest-standings 1` | 1.62 s，1 条 |
| 持续读取压测中访问比赛榜 | 全部 200，无 5xx |

## 5. 故障与恢复

| 场景 | 操作 | 结果 |
| --- | --- | --- |
| Worker 退出后积压 | 停止 Worker，提交 3 条（alice/bob/carol），确认 QUEUED 后重启 Worker | 24.77 s 内 3 条全部 `FINISHED`；每条 3 次尝试后 `SE`（go-judge 不可达），无任务丢失 |
| Redis 消息清空 | 清空 broker DB1/DB2 后重新提交 3 条，确认 QUEUED 再启动 Worker | 3 条全部投递并完成（24.77 s，均为无沙箱 `SE`）；消息长期丢失后的扫描重投沿用 A4/A7 证据 |
| 应用重启 | 多次停止/启动 API | 数据、会话与队列状态保留；`ready` 恢复 200 |
| 缓存清空 | `FLUSHDB` Redis DB0 | 榜单回源重建，冷 38.7 ms / 热 3.3 ms |
| 备份恢复 | 见 §7 | 通过 |

## 6. 权限与边界核对

| 检查 | 结果 |
| --- | --- |
| 私有题目详情（匿名 / 普通用户） | 404；管理员 200 |
| 普通用户访问管理接口 | 404 |
| 他人比赛提交详情/源码（匿名 / bob） | 404；本人 200 |
| 无 CSRF 提交（带合法 Origin） | 403 `CSRF_TOKEN_MISSING` |
| 非法 Origin 提交 | 403 `ORIGIN_NOT_ALLOWED` |
| 会话 Cookie | `HttpOnly; SameSite=lax; Path=/`；开发 `Secure=false`，生产需 HTTPS + `SESSION_COOKIE_SECURE=true` |
| 静态入口探测 `/data/testdata/`、`/testdata/`、`/.oj-restore-attempt`、`/../backend/.env` | Vite preview 返回 SPA `index.html`（200，665 B），无测试数据或秘密泄漏；Nginx 配置对这些路径返回 404，但未运行验证 |

## 7. 备份与恢复

- 备份：`backup.sh` 对 `oj_p7`（100 用户 / 1003 题 / 10,004 提交）在线执行，`storage_write_lock` + 快照，逐测试点校验；耗时 **1.05 s**，产物 906 KB，manifest 计数与数据库一致。
- 恢复：新库 `oj_p7_restored` + 新目录，清单/解包/暂存库核对/单事务恢复/发布/复核全部通过；耗时 **3.16 s**，`users=100 problems=1003 submissions=10004 contests=1 suites=2 cases=4`。
- 恢复后重建：练习榜 99 条（1.71 s）、比赛榜 1 条（1.62 s）；抽查 alice 昵称、`a-plus-b` 状态/可见性、7,000 条有效 AC 均一致。
- 失败重试与 `--force`/身份校验沿用 `tests/test_p6r_backup.py` 25 项回归（全量测试已包含）。

## 8. 待验收项、已知限制与上线阻断

### 阻断上线（需目标 Linux 环境复验）

1. **真实 go-judge 沙箱未运行**：`127.0.0.1:5050` 不可达，`OJ_REAL_JUDGE=1` 在文件列表阶段报 `JudgeUnavailable`；27 项真实沙箱用例 skip。需在具备 privileged/cgroup 的 Linux 上构建 `fastapi-oj-judge:1.14.0`，执行 A3/A4 真实用例与 A8.2 判题吞吐，记录镜像 digest。
2. **Nginx 容器入口未运行**：本机无 Nginx/Docker；E2E 使用 Vite preview 同源入口。需在目标环境执行 `nginx -t` 并用 `deploy/compose.prod.yml` 验证静态回退 404、`/api` 反代、Cookie/CSRF 与上传。
3. **生产镜像未构建**：`deploy/Dockerfile.backend`、`Dockerfile.frontend`、`compose.prod.yml` 仅通过 YAML 解析与静态审阅，未构建，无镜像 digest。

### 容量与性能

4. 100 并发读取 p95 929 ms，未达建议目标 500 ms；50 并发 p95 378 ms 达标。单 Windows 进程约 195 req/s；需 Linux 多 worker 或更高规格复测。
5. 未执行“超载突发 → 429 → 恢复”专项；限流规则由既有 API 回归覆盖（A4/A5/A7R），本轮只验证了 20/s 正常受理与积压恢复。
6. 判题队列等待、执行耗时、判题吞吐、真实 SE 比例均无数据（无沙箱）。

### 其他

7. 前端生产包 6.0 MiB，Monaco chunk 超过 500 kB 告警；功能不受影响，可按需拆包。
8. Vite preview 对未知路径做 SPA 回退（200 index.html），与 Nginx 配置的 404 语义不同；未泄漏测试数据，但生产必须用 Nginx 复核。
9. 备份恢复的 `verify` 阶段需要 `CREATEDB`，恢复角色需要目标库 `public` CREATE（标记表）。
10. 同一目标并发恢复未串行化；覆盖授权依赖 `st_dev`/`st_ino`（详见 `OPERATIONS.md` §7.5）。

## 9. 复现命令

```bash
# 后端测试（测试依赖在 15432/16379；Windows 用短 basetemp 规避 WinError 206）
cd backend
OJ_PG_BIN=/path/to/pg/bin uv run --frozen python -u -m pytest -q tests tests_unit --basetemp=/tmp/ojtest

# 静态
uv run ruff check . && uv run ruff format --check . && uv run mypy app && uv lock --check

# 前端
cd ../frontend && pnpm install --frozen-lockfile && pnpm test && pnpm type-check && pnpm build
pnpm exec vite preview --host 127.0.0.1 --port 8080   # /api -> :8000

# 真实沙箱（需 Linux + go-judge v1.14.0）
cd ../backend && OJ_REAL_JUDGE=1 uv run --frozen pytest -q tests/test_judge_real.py

# 备份 / 恢复
cd ..
DATABASE_URL=postgresql+psycopg://oj:oj@127.0.0.1:5432/oj \
TEST_DATA_DIR=/srv/oj/testdata BACKUP_ROOT=/srv/oj/backups bash deploy/backup/backup.sh
BACKUP_DIR=/srv/oj/backups/<stamp> \
TARGET_DATABASE_URL=postgresql+psycopg://oj:oj@127.0.0.1:5432/oj_restored \
TARGET_TEST_DATA_DIR=/srv/oj-restored/testdata bash deploy/backup/restore.sh
```

## 10. A8 清单对照

| 条目 | 状态 |
| --- | --- |
| 干净仓库/空库启动全部必要服务 | 本地通过（PG/Redis 独立实例；Docker 路径未验） |
| 本地同源账号、刷题、比赛、管理操作 | 通过（Vite preview；Nginx 未验） |
| 数据库升级、应用重启保留数据与任务恢复 | 通过 |
| 后端检查、集成测试、前端类型/构建、浏览器 E2E | 通过 |
| 真实沙箱测试与故障注入报告 | 沙箱阻断；故障注入部分通过 |
| 已知限制、待验收项、阻断项 | 已记录 |
| 1000 题、10000 提交、百名用户 | 通过 |
| 100 虚拟用户混合认证读取 | 通过（100 并发 p95 930 ms） |
| 20 次/秒持续 30 秒受理 | 通过（600/600 202） |
| 真实轻/重题判题吞吐 | 未执行（无沙箱） |
| 持续判题时查询排行榜 | 未执行（无沙箱）；读取压测含比赛榜 |
| 缓存失效后榜单重建 | 通过（冷 38.7 ms / 重建 1.71 s） |
| 超载限流与积压恢复 | 积压恢复通过；超载突发未执行 |
