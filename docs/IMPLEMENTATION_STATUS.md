# 实施状态（IMPLEMENTATION_STATUS）

本文由执行者在每个阶段结束时更新。下次对话先读取本文，再核对实际源码、git 状态与运行结果后继续。

最后更新为 2026-11-25。正式版第二批邮箱账号已完成本地闭环，正式域名和邮件服务商实测留到试运行。A13R 的真实浏览器故障注入仍待验证。

## 当前进度

| 阶段 | 状态 | 验收依据 |
| --- | --- | --- |
| P0 规格定稿 | ✅ 完成（2026-11-06） | A0 |
| P1 基础设施与账号 | ✅ 完成（2026-11-06，含审阅后修订 R1–R6） | A1、A1R（已逐项回填） |
| P2 题库与后台 | ✅ 完成（2026-11-06，含审阅后 P2-R1–R5 修订） | A2、A2R（均已逐项回填） |
| P3 真实判题闭环 | ✅ 完成（2026-11-06，含审阅后 P3-R1–R4 修订） | A3、A4、A3R/A4R（已逐项回填） |
| P4 刷题体验与练习榜 | ✅ P4-R 修订完成（2026-11-07） | A5（基础）、A5R（已逐项回填） |
| P5 比赛 | ✅ 完成并通过独立验收（2026-11-19） | A6、A6R，A4 的比赛截止重放条目通过 |
| P6 运维管理 | ✅ 完成并通过独立复核（2026-11-21，`b88e50e`） | A7、A7R.1–A7R.7、A4 批量重判 |
| P7 联调、压测与交付 | ✅ P7-R 部署收尾通过定向独立验收（`03d7c14`） | A8.4、A8.5；发版前完整验证待执行 |
| Windows 原生判题适配 | ✅ A8.6–A8.8 定向验证通过，A8.8 独立复核通过（`db1b216`） | A8.6、A8.7、A8.8；完整 E2E/压测待发版候选 |
| 账号管理与密码恢复 | ✅ A10 已交付，A10R 独立复核通过（`aa62e29`） | A10、A10R；完整 E2E/压测待发版候选 |
| 题库练习进度与通过率 | ✅ A11 已交付，A11R 独立复核通过（`1c4efe3`） | A11、A11R；完整 E2E/压测待发版候选 |
| 比赛后台选题与版本绑定 | ✅ A12 已交付，A12R 独立复核通过（`d398937`） | A12、A12R |
| 首个发版候选 | `d398937` 候选实测与容量复测完成，最新证据 `4b28c61` | A8.9 |

**候选源码为 `d398937`，功能、真实 Linux 判题、恢复和容量复测证据已记录。** 双 API 的 50 并发纯读取达标。100 并发和 50 读 + 20/s 写的混合窗口均超 500 ms，部署时需按实际负载确定容量。见 [容量复测报告](DELIVERY_REPORT.md#a89-容量复测120-账号受理与-12-api-进程2026-11-23)。

仓库状态：git 已 init；已存在 `AGENTS.md`、`.gitignore`、`backend/`（含 `uv.lock`、`data/testdata` 已 gitignore）、`frontend/`（含 `pnpm-lock.yaml`、`src/api/schema.d.ts`、Monaco 依赖）、`deploy/`（`compose.dev.yml`、`compose.test.yml`、`judge/`、`nginx/oj.conf`）、`docs/openapi.json`；P1–P6 阶段均已保留可回退提交。

## P0 交付物

| 交付项 | 位置 |
| --- | --- |
| 最小接口契约（登录、CSRF、公开题目、比赛题面、提交、评测、排行榜、管理版本与数据包） | `docs/API_CONTRACT.md` §3–§10 |
| DTO 字段类型/可空性、编号字符串化、UTC 时间、分页、错误对象与状态码 | §1、§3–§9 |
| manifest format_version=1 JSON Schema + 两个合法包样例 + 14 个非法样例 | §13 |
| 题目版本 / current_run_id / effective_run_id / attempt_token / outbox 关系与状态机 | §12 |
| 练习榜、比赛榜算例（覆盖 CE、WA、重判、同分、截止边界） | §14 |
| 决策清单：定稿 10 项、可逆 8 组、原待确认 5 项（已确认采用）、文档一致性检查 | §15 |
| 运行环境核验记录 | 下方“运行环境核验” |
| 依赖版本与锁文件策略 | ✅ P1 已确认并锁定，见下方“依赖版本与锁文件” |

## P0 修订轮（2026-11-06 第二轮）

项目所有者确认采用 §15.3 五项默认规则（并发重判 409、赛中未报名不可见题面、赛后回顾需登录、练习榜零通过默认展示、幂等重放 202），契约中“待确认”标记已全部移除。审阅发现问题的修正：

1. **比赛算例**：甲三题全解，阶段一罚时 6600（原误写 3600/2 题）→ 阶段二重判后 5100；新增己(u6) 演示同罚时按最后 AC 时间分序，两阶段榜位全部重算（见 API_CONTRACT §14.2）。
2. **幂等哈希与重判作用域**：唯一键改为 `(user_id, scope, idempotency_key)`，scope = `submit.practice` / `submit.contest` / `rejudge`；`request_hash` 定义为 scope + 路由标识 + 请求体全字段（源码按原始字节）的规范拼接（§1.7）。
3. **第三次 attempt 语义**：`attempt_count` = 已领取次数，最多 3 次（含首次）；第 3 次仍遇基础设施错误才 FINISHED+SE，确定性数据错误直接 SE 不重试，用户程序失败/CE 永不重试（§12.3，对齐方案 §7.3/§8.1）。
4. **权限状态码冲突**：`/admin/*` 对非管理员统一 404（删除“路由级 403”矛盾表述），`FORBIDDEN` 改为保留码；登录先验密码，仅密码正确且禁用才 403 `ACCOUNT_DISABLED`；赛中匿名读题面改 401（§1.6/§1.8/§3.2/§7.2）。
5. **DTO 可空性补齐**：新增 SubmissionAccepted、Language、Tag、PublicPracticeStats、MeResponse、ContextInfo、ContestProblemItem/Detail、ValidationReport 的字段/可空性表。
6. **管理版本 DTO**：新增 AdminProblemDetail、AdminVersionSummary、AdminVersionDetail（§10）。
7. **重判接口**：新增 `POST /admin/submissions/{id}/rejudge` 与 `RejudgeAccepted` DTO、幂等与前置条件（§10.3）；与方案 §11 管理接口集合含 rejudge 对齐。
8. **时间精度**：RFC 3339 UTC 毫秒精度（`SSS`+`Z`），窗口判定用数据库微秒精度，边界样例以毫秒构造（§1.3）。
9. **一致性复核**：三份基线文档与本状态文件的核对结果记入 API_CONTRACT §15.4；基线文档本身无需修改。
10. **依赖版本**：全部标记为候选，**待 P1 `uv lock` / `pnpm install` 解析与运行验证后确认**。

## 运行环境核验（2026-11-06，实测）

### 主机（Windows）

| 项 | 实际值 | 命令/来源 |
| --- | --- | --- |
| 操作系统 | Windows 10 IoT Enterprise LTSC，10.0.19044 (Build 19044) | `Get-CimInstance Win32_OperatingSystem` |
| PowerShell | 7.6.9 | `$PSVersionTable.PSVersion` |
| Python（PATH 默认） | 3.11.9（**非基线 3.12**） | `python --version` |
| Python（uv 托管，目标版本） | CPython 3.12.13 已安装 | `uv python list --only-installed` |
| uv | 0.11.19 | `uv --version` |
| Node.js | 24.16.0 | `node --version` |
| npm | 11.13.0 | `npm --version` |
| pnpm | 10.34.7（fnm 管理） | `pnpm --version` |
| git | 2.54.0.windows.1 | `git --version` |
| Docker（Windows 侧） | 未安装（`docker` 不在 PATH）；**统一改用 WSL2 内 Linux Docker Engine**，见下方“环境准备” | `Get-Command docker` |
| PostgreSQL（Windows 侧） | 未安装；由 Docker `postgres:17` 容器提供（17.11，冒烟通过） | 见“环境准备” |
| Redis（Windows 侧） | 5.0.14.1（旧，弃用）；由 Docker `redis:7` 容器提供（冒烟 PONG） | 见“环境准备” |
| go-judge | **未安装**（P3 阶段进判题镜像） | 本机与 WSL 均未找到 |
| 网络 | PyPI、npm Registry、GitHub API 均可达（用于取版本与拉取依赖） | 实测 2026-11-06 |

### Linux（WSL2）

| 项 | 实际值 | 命令 |
| --- | --- | --- |
| 发行版 | Ubuntu 24.04.1 LTS（WSL2，默认发行版，初始为 Stopped） | `wsl -l -v`；`/etc/os-release` |
| 内核 | 6.18.54.1-microsoft-standard-WSL2 x86_64 | `uname -a` |
| cgroup | cgroup v2，`cgroup2 on /sys/fs/cgroup (rw,...,nsdelegate)`，控制器 `cpuset cpu io memory hugetlb pids rdma` | `mount \| grep cgroup`；`cat /sys/fs/cgroup/cgroup.controllers` |
| CPU / 内存 | 16 逻辑核 / 7.5 GiB | `nproc`；`free -m` |
| Python | 3.12.3（`/usr/bin/python3.12`） | `command -v python3.12` |
| g++ / go / go-judge / psql（WSL 宿主） | **未安装**（g++/go-judge 改由判题镜像提供，psql 由 postgres 容器提供，不再需要宿主安装） | `command -v` 逐项核验 |
| **Docker Engine（WSL2）** | **29.9.3（client=server），Compose v5.7.0，systemd 托管 active，overlayfs，cgroup 驱动 systemd** | 见下方“环境准备” |

### 环境准备（P1 第一步，2026-11-06 实测）：WSL2 Linux Docker Engine

按项目所有者要求，环境准备统一到 WSL2 内 Docker Engine（不用 Docker Desktop）。

安装命令与结果：

```bash
# 在 WSL2 Ubuntu 24.04（root，systemd=running，/etc/wsl.conf [boot] systemd=true）
curl -fsSL https://get.docker.com -o /tmp/get-docker.sh && sh /tmp/get-docker.sh   # 成功
systemctl enable --now docker                                                      # active
docker version          # client=29.9.3 server=29.9.3
docker compose version  # v5.7.0
docker info             # storage=overlayfs cgroup=systemd kernel=6.18.54.1-microsoft-standard-WSL2
docker run --rm hello-world   # "Hello from Docker!" 通过
```

镜像拉取与冒烟（digest 已记录，P3 判题镜像另记）：

| 镜像 | digest | 冒烟结果 |
| --- | --- | --- |
| `hello-world` | `sha256:c567b231f65614688711a75f31518a064258a51d442117a3e771a3a8fdba78ef` | 运行通过 |
| `postgres:17` | `sha256:748a18a54d3842d43bc156f0840d78029b8d349e0feca98c12b9c4ce3404a6b3` | 容器启动，`psql select version()` → PostgreSQL 17.11 |
| `redis:7` | `sha256:2e3eb11462c4e3759e6972678dd051d150ff54b1e60714b3c33b701260172a90` | 容器启动，`redis-cli ping` → PONG |
| `python:3.12-slim` | `sha256:4840d514c583a4d3d8cad3940e68dee6f0f6f3635c12fcd0a3d74c21a5b93a54` | 已拉取（后端/Worker 镜像基底） |
| `nginx:alpine` | `sha256:b2f80f8f88146b0772fdcc7d92cea621aa8c2889fa8d07ed61d4884fcea53e09` | 已拉取（同源入口基底） |

结论（原“结论”条目同步更新）：

- Python、Node、包管理器（uv / pnpm）条件满足，可生成并提交锁文件。
- cgroup v2（WSL2）+ Docker Engine 29.9.3 就绪；**go-judge 真实联调在 P3 通过判题镜像（构建时安装 g++、放入 go-judge v1.14.0）完成**，宿主无需 g++。
- **Docker 缺口已解决**（WSL2 Engine）；Compose 交付从 P1 起在该环境验证，原“待验收”标记解除。
- **PostgreSQL / Redis 7 由容器提供**，冒烟已通过；P1 直接起容器作为开发与测试依赖（本机 Windows Redis 5 弃用）。
- go-judge 锁定版本：**v1.14.0**（GitHub latest release，published 2026-11-04）；API 字段、鉴权、资源单位与 copyOut 语义在 P3 按该版本复核，镜像 digest 在 P3 记录。

## 依赖版本与锁文件

选定版本基于 2026-11-06 查询 PyPI/npm 最新稳定版，兼容 Python 3.12 与方案基线。**✅ 已确认（2026-11-06 P1）**：`uv lock` 成功解析 73 包并 `uv sync --frozen` 还原；`pnpm install` 全部固定版本解析成功并生成 `pnpm-lock.yaml`。**celery 5.7.0 + redis-py 8.1.0 broker 组合已实际收发消息验证通过**（`backend/tests/test_celery_broker.py`：send_task → solo 池 worker 子进程 → 返回结果）。锁文件生成方法：

- 后端：`backend/pyproject.toml` 中 `requires-python = ">=3.12,<3.13"`，直接依赖按下表固定（`==`），用 `uv lock` 生成 `uv.lock`，`uv sync --frozen` 还原；CI/本地以 `uv run` 执行。升级依赖需显式改 `pyproject.toml` 后重新 `uv lock` 并跑回归。
- 前端：`frontend/package.json` 直接依赖按下表固定精确版本，`pnpm install`（pnpm 10）生成并提交 `pnpm-lock.yaml`，还原用 `pnpm install --frozen-lockfile`。

| 后端（Python 3.12.13 / uv） | 版本 | 后端（续） | 版本 |
| --- | --- | --- | --- |
| fastapi | 0.162.0 | argon2-cffi | 25.1.0 |
| pydantic | 2.14.3 | structlog | 26.1.0 |
| pydantic-settings | 2.16.2 | bleach | 6.4.0 |
| uvicorn | 0.54.0 | python-multipart | 0.0.33 |
| sqlalchemy | 2.1.8 | email-validator | 2.3.0 |
| alembic | 1.20.1 | jsonschema | 4.26.0 |
| psycopg[binary] | 3.3.8 | httpx | 0.28.1 |
| psycopg-pool | 3.3.3 | anyio | 4.16.0 |
| celery | 5.7.0 | pytest | 9.2.0 |
| redis | 8.1.0 | pytest-asyncio | 1.4.1.post1 |
| greenlet | 3.5.6 | pytest-cov | 7.1.0 |
| | | ruff | 0.17.4 |
| | | mypy | 2.4.1 |

注：Celery 5.7 与 redis-py 8.1.0 兼容性**已由 `uv lock` 解析 + 实际收发消息测试确认**（2026-11-06），无版本冲突。前端 `eslint`、`monaco-editor` 未纳入 `package.json`（[可逆]：在 P4/P5 需要时再引入；monaco 属 P4 编辑器依赖）；`vitest` 已于 A1R 小修轮引入（5.1.0，`pnpm test`）。前端候选表中的 `@vue/tsconfig`、`eslint*` 同 eslint 处理，其余固定版本均已解析锁定。

| 前端（Node 24 / pnpm 10） | 版本 |
| --- | --- |
| vue | 3.5.45 |
| vue-router | 5.4.0 |
| pinia | 4.1.0 |
| element-plus | 2.14.7 |
| monaco-editor | 0.57.0 |
| vite | 8.3.6 |
| @vitejs/plugin-vue | 6.0.10 |
| typescript | 5.9.3（保守线；npm latest 为 7.0.2 原生编译器，暂不采用） |
| vue-tsc | 3.3.14 |
| @vue/tsconfig | 0.9.1 |
| @types/node | 26.6.6 |
| vitest | 5.1.0 |
| eslint / @eslint/js / globals | 10.14.0 / 10.0.1 / 17.14.0 |

Compose 镜像（P1 起使用，上线前固定 digest）：`python:3.12-slim`（后端/Worker 基底）、`postgres:17`、`redis:7`、`nginx:alpine`；判题镜像在 P3 构建并记录 digest，包含 go-judge v1.14.0、固定 g++ 与 Python 版本。

## P0 一致性检查与缺口

完整的一致性检查结果、定稿决策与可逆选择见 `docs/API_CONTRACT.md` §15（原 5 项待确认规则已于修订轮被所有者采用，状态见 §15.3）。P0 时列出的 5 项缺口及其当前状态：

1. **无 git 历史、无 AGENTS.md、无源码**：✅ 已解决（2026-11-06 P1）——git init、`AGENTS.md`、源码骨架均已建立，每阶段保留可回退提交。
2. **无 Docker**：✅ 已解决（2026-11-06）——WSL2 Linux Docker Engine 29.9.3 + Compose v5.7.0，见“环境准备”。
3. **无 PostgreSQL**：✅ 已解决——Docker `postgres:17`（17.11）冒烟通过。
4. **Redis 版本不符**：✅ 已解决——Docker `redis:7` 冒烟通过，Windows 侧 Redis 5 弃用。
5. **WSL2 缺 g++/go/go-judge**：改由 P3 判题镜像提供（Docker 构建时安装），宿主不再需要；P3 前置为镜像构建步骤。

## P1 交付与实际验证（2026-11-06，实测）

### 交付物

| 交付项 | 位置 |
| --- | --- |
| 仓库骨架与硬性约束 | `AGENTS.md`、`.gitignore` |
| 后端依赖锁定 | `backend/pyproject.toml`（直接依赖全部 `==` 固定）、`backend/uv.lock`（73 包） |
| 配置 / 结构化日志 / 统一错误 | `app/core/config.py`、`app/core/logging.py`（structlog + 脱敏）、`app/core/errors.py`（错误信封 `{code,message,details,request_id}`） |
| 健康检查 | `GET /api/v1/health/live`、`/ready`（DB `SELECT 1` + Redis ping，失败 503 + `details.checks`），根路径别名 `/health/*` |
| 数据模型与迁移 | users / user_sessions / password_reset_tokens；`backend/migrations/versions/0001_initial_accounts.py`（`alembic upgrade head` 通过） |
| 依赖容器 | `deploy/compose.dev.yml`（postgres:17 + redis:7，healthcheck）；`backend/.env.example` |
| 账号闭环 API | 预会话/`GET /auth/csrf`、注册、登录、退出、me、资料（GET/PATCH `/users/me`、`GET /users/{username}`）、改密码、重置凭据完成；见 API_CONTRACT §3（含新增 §3.3） |
| 安全 | Argon2id（m=19456,t=2,p=1，dummy hash 平滑时序）、服务端会话 SHA-256 摘要存储、CSRF（稳定令牌 + Origin/Referer）、登录/注册双限流（Redis 固定窗口，fail-open）、`/admin/*` 非管理员一律 404 |
| 管理 CLI | `uv run python -m app.cli {init-admin,disable-user,enable-user,issue-reset-token}`（交互式，init-admin 支持 `--force`） |
| Celery | `app/tasks/celery_app.py`（json、UTC、acks_late、prefetch=1）+ smoke 任务 |
| 前端基础 | Vue3+TS+Vite+Pinia+Router+Element Plus；登录/注册/设置/首页视图、路由守卫、`apiFetch` 错误信封解析、CSRF 自动重取重试；`pnpm-lock.yaml` |
| OpenAPI 与前端类型 | `docs/openapi.json`（17 paths / 16 schemas）→ `pnpm gen:api` → `src/api/schema.d.ts` |

### 实际命令与结果（A1）

```text
cd backend && uv lock && uv sync --frozen              # 成功，73 包
uv run pytest -q                                       # 19 passed（含 broker 真实收发）
uv run mypy app                                        # Success — 30 files
uv run ruff check . && uv run ruff format --check .    # All checks passed / clean
cd backend && uv run alembic upgrade head              # 0001_initial_accounts 应用成功
cd frontend && pnpm install                            # 锁文件生成，无告警
pnpm gen:api && pnpm type-check && pnpm build          # 均成功（见已知问题：chunk 体积告警）
浏览器走查（vite 5173）：注册 → 登录态导航 → 设置改昵称 → 退出 → 匿名访问 /settings 重定向 /login?next=   # 全部通过
GET /api/v1/health/ready                               # 200 {"database":true,"redis":true}
GET localhost:5173/api/v1/health/live（vite 代理）      # 200 {"status":"ok"}
匿名/普通用户 /admin/*                                 # 404（测试覆盖）
```

### 开发环境注意事项（Windows + WSL2，[可逆] 记录）

1. **WSL 3.0.3 会在最后一个 `wsl.exe` 客户端断开后整体关闭 VM**（systemd 优雅停 docker，容器 `Exited(0)`），表现为 pytest 连接 5432 超时。跨命令依赖 PG/Redis 时必须先起保活：`wsl -d Ubuntu -- bash -lc 'sleep 14400'` 后台运行，并用 `uptime` 确认 VM 持续存活。
2. **Windows 下启动开发服务器必须用 `uv run python -m app --port 8000`**（`backend/app/__main__.py`）。原因：uvicorn ≥0.36 在 Windows 经 `asyncio_loop_factory` 强制 `ProactorEventLoop`，psycopg 异步无法使用；入口设 `WindowsSelectorEventLoopPolicy` 并以 `loop="none"` 让 uvicorn 按 policy 创建事件循环。`uvicorn app.main:app` 直接启动会 503（`ready` 的 database 检查失败）。
3. vite dev 监听 `::1:5173`（localhost 解析到 IPv6），`127.0.0.1:5173` 拒绝连接；浏览器与代理测试用 `http://localhost:5173`（[可逆]，如需固定可加 `server.host`）。
4. 测试 `conftest.py` 在 win32 下同样先设 Selector policy；`asyncio_mode=auto` + session 级事件循环作用域。
5. **测试连接必须写 `127.0.0.1` 而非 `localhost`**（A1R R1 实测记录）：`compose.test.yml` 仅发布 `127.0.0.1` 端口，`localhost` 解析到 `::1` 时 psycopg 连接在 `wait_conn` 永久等待且无报错（修订轮测试随机挂起的根因，py-spy 与端口探针定位：`127.0.0.1:15432 OK / ::1:15432 FAIL`）。`backend/.env.test` 已固定 `127.0.0.1`；如改为发布 `::1` 需同步复核 envcheck。

## P1 独立审阅与修订计划

审阅基线为 `61d07f7`。审阅者复跑现有 19 项后端测试、ruff、mypy、前端类型检查和构建，结果通过。额外复核与真实数据库验证发现以下修订项。

| 编号 | 问题 | 审阅证据 | 状态 |
| --- | --- | --- | --- |
| R1 | 测试配置继承业务目标，清理边界不足 | 只读复核确认业务 /oj 和 Redis /0 配置可被保留 | ✅ 已修订（2026-11-06） |
| R2 | 同一重置凭据并发消费 | 两个请求均返回 204 | ✅ 已修订（2026-11-06） |
| R3 | 过期 Cookie 的 CSRF 恢复失败 | 两轮重新获取后登录均为 403 CSRF_TOKEN_INVALID | ✅ 已修订（2026-11-06） |
| R4 | 自带转发头绕过注册限流 | 同来源轮换头后六次均为 201 | ✅ 已修订（2026-11-06） |
| R5 | INVALID_CREDENTIALS 清空前端登录态 | 服务端改密失败后 me 仍为 200，前端处理链清空状态 | ✅ 已修订并浏览器回归（2026-11-06） |
| R6 | 公共首页缺少初始会话恢复 | 路由和 store 调用链确认 | ✅ 已修订并浏览器回归（2026-11-06） |

审阅中的临时数据库与 Redis 测试资源已清理。详细方案、证据、执行 Prompt 与验收要求见 `P1_REMEDIATION_PLAN.md` 和清单 A1R。上述通过记录代表原有测试结果，修订验收由执行者另行记录。

## 已知问题

- **前端 `pnpm build` 告警**：index chunk ~1MB（element-plus 全量引入）——后续阶段按需 `unplugin-auto-import`/手摇优化，[可逆]。
- **未纳入 P1 的依赖**（[可逆]，按需再引入）：前端 eslint、monaco-editor、@vue/tsconfig（vitest 已于 A1R 小修轮引入 5.1.0）。
- WSL VM 空闲关闭问题靠 keepalive 规避（见上），未改 `wsl.conf` 级配置；如复发可考虑 `wsl --manage` 保活方案。
- 性能验收目标（A8）在硬件确定前保持清单建议值，P7 按实测记录调整。

## P1 审阅后修订完成记录（2026-11-06，A1R）

### 修订内容与实际结果（R1–R6 逐项）

1. **R1 测试环境隔离**：新增 `deploy/compose.test.yml`（独立 project `fastapi-oj-test`，仅回环发布 15432/16379）、`backend/.env.test`、`backend/tests/envcheck.py` 纯函数校验（缺失 TEST_*、目标与业务重合、端口/库名/协议/回环/Redis logical DB 互异 → 连接与清理前直接失败）、`tests/conftest.py` 在导入 app 之前执行 `prepare_test_env` 并覆盖 `DATABASE_URL/REDIS_URL/CELERY_*`；新增 `tests/test_envcheck.py` 11 项单测。**关键发现**：compose 仅发布 IPv4 回环，`localhost` 解析到 `::1` 时连接永久挂起（测试随机卡死根因），`.env.test` 目标统一固定 `127.0.0.1`。
2. **R2 一次性凭据**：`auth_service.complete_reset` 改为 `SELECT … FOR UPDATE` 行锁 + 锁后取数据库当前时间校验有效期（初版用 `func.now()` 存在锁等待缺陷，小修轮更正为 `func.clock_timestamp()`，见“小修记录”）+ 同事务写密码与撤销会话（锁顺序 password_reset_tokens → users → user_sessions）；新增并发恰一次（`asyncio.Barrier` 同步 + 15s 等待上限）、提交前注入失败回滚、过期/随机凭据 422、成功后既有会话撤销回归。
3. **R3 会话恢复**：新增 `auth_service.evaluate_session`（SESSION_OK/MISSING/EXPIRED/INVALID_USER）作为认证、`resolve_session` 与 `/auth/csrf` 的统一判定；`GET /auth/csrf` 换发矩阵——过期/失效会话持久化删除旧记录后新建预会话并轮换 Cookie，有效会话复用不轮换；`set_session_cookie` 按 `pre_session_ttl_hours`/`session_ttl_days` 设置 TTL。
4. **R4 限流**：`_client_ip` 仅取 `request.client.host`（不读 X-Forwarded-For）；`app/__main__.py` `uvicorn.run(..., forwarded_allow_ips="")` 开发不信任任何转发头（生产由 Nginx 清洗 XFF 并限定受信来源）；登录拆分账号 5 次/分 与 IP 10 次/分，注册 5 次/时（对齐契约 §5.1 的 10/5/5）；修正 `.env.example` 过时键（`RATE_LOGIN_PER_MINUTE`→`RATE_LOGIN_ACCOUNT_PER_MINUTE`、IP 30→10）。
5. **R5 前端 401 分流**：`main.ts` 仅在错误码为 `AUTH_REQUIRED`/`SESSION_EXPIRED` 时清空登录态；`INVALID_CREDENTIALS` 等其余 401 不影响登录态。
6. **R6 首次导航恢复**：`stores/auth.ts` 会话状态机（uninitialized/loading/authenticated/anonymous）+ `sessionSeq`/`csrfSeq` 序号作废迟到响应 + `initPromise` 并发合并；路由守卫在 `uninitialized|loading` 时 `await initSession()`；网络/5xx 保留在 uninitialized，下一次导航重试，不伪造匿名。

**契约相邻复核**：管理写 `admin_write_guard`（先 `get_admin_user` 非管理员 404，再 `csrf_protect` 403）挂为路由级依赖，新增回归覆盖“无 CSRF 头/错误 Origin 仍 404”与“管理员资格通过后 403”；`health/ready` 按 `P1_REMEDIATION_PLAN.md` §8 默认值修订契约（修订前后值已记入 `API_CONTRACT.md` §9 行内注记：修订前 `status=ok`+字符串 `ok/fail`+queue 键，修订后 `status=ready`+布尔 checks，queue 检查 P3 扩展），实现补 `TypedDict` 响应模型使 OpenAPI 显式同形。

### 实际命令与结果

```text
wsl -d Ubuntu -- bash -lc 'cd /mnt/d/Code/Python/fastapi-oj/deploy && docker compose -p fastapi-oj-test -f compose.test.yml up -d'
                                                             # fastapi-oj-test-postgres/redis healthy（15432/16379）
                                                             # 清理：docker compose -p fastapi-oj-test -f compose.test.yml down -v
cd backend && uv run --frozen ruff check .                   # All checks passed!
uv run --frozen ruff format --check .                        # 41 files already formatted
uv run --frozen mypy app                                     # Success: no issues found (31 files)
uv run python -u -m pytest -q                                # 45 passed in 7.31s（本轮前基线 29，A1R 新增 16）
# OpenAPI 再导出（实际命令）：
uv run python -c "from app.main import create_app; import json, pathlib; app=create_app(); pathlib.Path('../docs/openapi.json').write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + chr(10), encoding='utf-8')"
cd frontend && pnpm gen:api && pnpm type-check && pnpm build # 均通过（schema.d.ts 同步；chunk 体积告警见已知问题）
uv run python -m app --port 8000                             # Windows 真实开发入口
GET http://127.0.0.1:8000/api/v1/health/live                 # 200 {"status":"ok"}
GET http://127.0.0.1:8000/api/v1/health/ready                # 200 {"status":"ready","checks":{"database":true,"redis":true}}
GET http://127.0.0.1:8000/health/ready                       # 200（根路径别名）
```

测试环境变量实际版本（`backend/.env.test`，由 `tests/envcheck.py` 校验后覆盖进进程）：

```ini
APP_ENV=test
TEST_DATABASE_URL=postgresql+psycopg://oj:oj@127.0.0.1:15432/oj_test
TEST_REDIS_URL=redis://127.0.0.1:16379/9
TEST_CELERY_BROKER_URL=redis://127.0.0.1:16379/1
TEST_CELERY_RESULT_BACKEND=redis://127.0.0.1:16379/2
ALLOWED_ORIGINS=http://testserver,http://localhost:5173,http://localhost:8000
```

### 业务标记与测试隔离核验

- 业务标记（测试前 → 测试后 → 浏览器走查后）：dev Redis `p1r:marker` = `before-OJ-P1` → `before-OJ-P1` → `before-OJ-P1`；dev PG `users` 计数 1 → 1 → 2（+1 为走查注册的 `walk-p1r-*`，属正常开发使用）。**测试 45 项全部落在 `fastapi-oj-test`（15432/16379），业务资源未被测试连接或清理**。
- 专用资源与清理范围：Compose project `fastapi-oj-test`、卷 `pgdata_test`；整体清理 `docker compose -p fastapi-oj-test -f compose.test.yml down -v`；测试内清理仅 TRUNCATE 三张账号表 + FLUSHDB 16379/9。

### 浏览器走查记录（Playwright headless，vite `localhost:5173` → 8000，12/12 PASS）

| # | URL | 操作 | 预期 | 实际 |
| --- | --- | --- | --- | --- |
| S1 | `/` | 匿名打开首页 | 匿名导航、无 whoami | PASS |
| S2 | `/settings` | 匿名直接访问 | 重定向 `/login?next=/settings` | PASS |
| S3 | `/register` | 提交注册表单 | 自动登录、显示昵称 | PASS |
| S4 | `/` | F5 刷新 | 恢复登录态（R6） | PASS whoami=走查用户A |
| S5 | `/settings` | 地址栏直接打开 | 恢复登录态并回填用户名（R6） | PASS |
| S6 | `/settings` | 用错误当前密码修改密码 | 显示“当前密码不正确”且保留登录态（R5） | PASS |
| S7 | `/settings` | 紧接着修改昵称 | 会话未被误清、保存成功（R5） | PASS 昵称已更新 |
| S8 | `/login` | 用正确当前密码修改密码 | 成功提示、回登录页、清登录态 | PASS |
| S9 | `/login` | 新密码登录 | 登录成功 | PASS |
| S10a | `/` | 拦截 `/auth/me` 返回 503 后打开首页 | 不伪造匿名、不崩溃 | PASS（首页未渲染、无 whoami） |
| S10b | `/` | 解除拦截后点导航“首页” | 下一次导航重试恢复会话 | PASS（首页渲染+whoami） |
| S11 | `/settings` | 服务端删除全部会话后访问 | 恢复为匿名并进 `/login?next=/settings` | PASS |

截图留存 `%TEMP%\oj_walk\s1..s11*.png`（11 张）。并发初始化共享与迟到响应作废为**代码核对**（`auth.ts` 的 `initPromise` 合并、`sessionSeq/csrfSeq` 序号丢弃）；CSRF 单次重试同为代码核对（`http.ts`/`auth.ts` 重取一次）。

### A1R 验收结果

`docs/ACCEPTANCE_CHECKLIST.md` A1R 共 34 项已逐项勾选（2026-11-06）。证据分类：**自动化实测**——`test_envcheck.py` 11 项、`test_p1_remediation.py` 16 项、既有回归 → 合计 45 passed；**浏览器实测**——上表 12 步；**代码核对**——CSRF 单次重试、并发合并/迟到作废、代理受信配置（`forwarded_allow_ips=""` + uvicorn `ProxyHeadersMiddleware` 受信/不受信双向单元验证）。

### A1R 小修记录（2026-11-06 第二轮，针对提交 27630ae）

1. **initPromise 释放**：`stores/auth.ts` 的 `initSession` 改为最外层 `try/finally`——原 `finally` 只挂在其后的 try 上，`ensureCsrf()` 首次失败走提前 `return` 时绕过释放，`initPromise` 永久停留非空，后续导航一直拿到已结算的旧 Promise、会话恢复永不重试。
2. **锁后有效期检查**：`auth_service.complete_reset` 锁后取时改用 `func.clock_timestamp()`——`now()` 是事务开始时间（BEGIN 早于锁等待），锁等待跨过 `expires_at` 后仍会放行已过期凭据；`clock_timestamp()` 取值时求值，锁等待时长纳入过期判断。
3. **回归测试（各 1 份，均已反向验证可捕获旧缺陷）**：
   - 后端 `test_p1_remediation.py::test_reset_token_expired_during_lock_wait_rejected`（现 17 项）：凭据有效期置为 300ms 后届满，独立会话 `with_for_update()` 持行锁迫使消费方等待 500ms，解锁后断言 422、凭据未消费、旧密码有效。临时换回 `func.now()` 实测失败（204 放行，锁等待 521ms），随后恢复。
   - 前端：引入 **vitest 5.1.0**（`package.json` 增 `"test": "vitest run"`，新增 `vitest.config.ts`、`src/stores/auth.spec.ts` 2 项——首次 CSRF 失败不抛出且状态回 uninitialized、下一次导航真正重试成功）；临时还原旧结构实测失败（getCsrf 仅 1 次、getMe 未调用），随后恢复。`pnpm-lock.yaml` 已随本轮提交（vitest 由“按需再引入”提前至本小修，锁文件已更新）。
4. **实际命令与结果（复跑完整检查）**：

```text
cd backend && uv run --frozen ruff check .                    # All checks passed!
uv run --frozen ruff format --check .                         # 41 files already formatted
uv run --frozen mypy app                                      # Success: no issues found (31 files)
uv run python -u -m pytest -q                                 # 46 passed in 8.80s（A1R 基线 45 + 本轮 1）
cd frontend && pnpm gen:api                                   # schema.d.ts 无 diff
pnpm test                                                     # 2 passed（vitest 5.1.0）
pnpm type-check && pnpm build                                 # 通过（chunk 体积告警同已知问题）
python 走查脚本（Playwright headless）                          # 12/12 PASS，S10a/S10b 失败→重试链路仍通过
```

5. **A1R 回填**：`ACCEPTANCE_CHECKLIST.md` A1R 追加“小修补充”3 项已勾选；本节为实施状态回填。修订提交号见对话记录（父提交 `27630ae`）。

### 下一步

先完成当前 P2 审阅后修订与 A2R，随后按 `docs/AI_EXECUTION_PROMPTS.md` 第 5 节执行 P3。

## P2 交付与实际验证（2026-11-06，实测）

### 交付物

| 交付项 | 位置 |
| --- | --- |
| 数据模型与迁移 | `backend/app/models/problem.py`（Tag/Problem/ProblemTag/ProblemVersion/TestSuite/TestCase/AuditLog）、`backend/migrations/versions/0002_problems_test_data.py`（7 表 + 循环 FK `use_alter` + 索引 + 完整 downgrade） |
| 私有存储 | `backend/app/storage/__init__.py`：路径防穿越、`atomic_publish`（同内容去重 + 跨设备暂存改名）、`read_test_file`（Worker 只读、单文件上限）、`gc_test_data`（tmp/无引用套件/无引用内容目录，dry-run 支持） |
| 数据包校验 | `backend/app/services/manifest_schema.py`（§13.2 Schema）、`test_package.py`（§13.4 全 15 码 + 流式解压 + 压缩率上限 + content_hash）、`markdown.py::clean_markdown`（bleach + 危险协议中和）、`audit.py` |
| 业务服务 | `backend/app/services/problem_service.py`（建题/改题/版本克隆/草稿编辑/发布校验 errors[]/归档/标签 upsert/序列化） |
| API | `backend/app/api/problems.py`（`GET /tags`、`GET /problems`、`GET /problems/{slug}`，公开口径统一 `PROBLEM_NOT_PUBLISHED` 404）、`backend/app/api/admin_problems.py`（§10.1 九路由 + 上传/查询套件） |
| CLI | `backend/app/cli.py`：`seed-demo`（幂等真实链路）、`gc-test-data [--grace-hours] [--dry-run]` |
| 前端 | `src/api/{problems,markdown}.ts`、`http.ts::apiUpload`、`views/ProblemsView.vue`、`ProblemDetailView.vue`、`views/admin/{AdminProblemsView,AdminProblemDetailView}.vue`、路由守卫与导航入口、`src/api/markdown.spec.ts` |
| 部署 | `deploy/nginx/oj.conf`（仅 `/api/` 反代 + 前端静态路由回退；不含任何指向私有测试数据卷的 root/alias） |
| 契约 | `docs/API_CONTRACT.md`：§13.4 增加第 15 行 `FILE_TYPE_INVALID`（目录项/设备文件等非普通条目）；§10 `AdminProblemDetail` 增加 `versions: AdminVersionSummary[]`（详情返回完整列表，列表接口项为空数组） |

### 实际命令与结果

```text
wsl -d Ubuntu -- bash -lc 'cd /mnt/d/Code/Python/fastapi-oj/deploy && docker compose -p fastapi-oj-test -f compose.test.yml up -d'
                                                             # 专用测试栈 127.0.0.1:15432/16379
cd backend && uv run alembic upgrade head                     # 业务库 0002_problems_test_data 应用成功
uv run python -m app.cli seed-demo                            # 演示题目已发布：problem_id=1 version=v1 suite=1 cases=2
uv run python -m app.cli seed-demo                            # 演示题目 a-plus-b 已是最新（v1，套件 1）——幂等
uv run --frozen ruff check .                                  # All checks passed!
uv run --frozen ruff format --check .                         # 55 files already formatted
uv run mypy app                                               # Success: no issues found in 41 source files
uv run python -u -m pytest -q                                 # 112 passed in 17.13s（P1 基线 46 + P2 新增 66）
# OpenAPI 再导出：
uv run python -c "from app.main import create_app; import json, pathlib; app=create_app(); pathlib.Path('../docs/openapi.json').write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + chr(10), encoding='utf-8')"
cd frontend && pnpm gen:api                                   # schema.d.ts 同步（新增题目/版本/套件 DTO 与路由）
pnpm test                                                     # 2 files / 6 tests passed（含 markdown XSS 4 项）
pnpm type-check && pnpm build                                 # 通过（chunk 体积告警见已知问题）
```

### 浏览器真实闭环（Playwright headless，12/12 PASS）

脚本 `%TEMP%\oj_p2_walkthrough.py`，截图 `%TEMP%\oj_p2_walk\`（12 张）；前置：dev 栈 5432/6379 + `uv run python -m app --port 8000` + `pnpm dev`（`http://localhost:5173`）+ 管理员 `walkadmin`。

| # | 操作 | 预期 | 实际 |
| --- | --- | --- | --- |
| S1 | 管理员登录 | 登录成功、导航出现「管理」 | PASS |
| S2 | 管理端新建公开题 | 进入详情并生成 v1 草稿 | PASS |
| S3 | 编辑题面（含 `script`/`onerror`/`javascript:`）并保存草稿 | 保存成功、服务端清洗 | PASS |
| S4 | 上传 A+B 数据包 | 报告 ok、2 测试点、4 文件 | PASS（自动绑定测试集） |
| S5 | 点击发布 | 版本发布、题目状态已发布 | PASS |
| S6 | 退出登录 | 导航回到匿名态 | PASS |
| S7 | 匿名题库搜索 | 公开题目出现在列表 | PASS |
| S8 | 匿名打开详情 + 复制样例 | 题面渲染；无 script/onerror/javascript:；剪贴板得到 `1 2` | PASS |
| S9 | 匿名打开私有题 | 统一 404 错误态 | PASS |
| S10 | 管理端查看已发布版本 | 版本只读、编辑器禁用 | PASS（`v1 编辑（已发布 · 只读）`） |
| S11 | 归档题目 | 状态已归档、公开列表与详情均消失 | PASS |
| S12 | 上传缺 manifest 的坏包 | 报告未通过并定位 `MANIFEST_NOT_FOUND` | PASS |

### Nginx 私有数据不暴露（容器实测）

`nginx:alpine` 加载 `deploy/nginx/oj.conf`，挂载 `frontend/dist` 为静态根；`curl` 结果（Windows → `127.0.0.1:18080`）：

```text
200  /
200  /problems
200  /problems/a-plus-b
404  /../data/testdata/manifest.json        （curl --path-as-is）
404  /static/../../etc/passwd               （curl --path-as-is）
404  /%2e%2e/                               （curl --path-as-is）
404  /etc/passwd
```

404 响应仅含 nginx 默认页（`server_tokens off`，无文件系统信息）。说明：不带 `--path-as-is` 时 curl 会在客户端把 `%2e%2e` 归一为 `/`，故验证命令必须带该参数。

### 契约修订记录（2 条）

1. **§13.4 新增第 15 行**：`ZIP 内目录项冒充普通文件、设备文件等非普通条目（符号链接除外，见 #9）| FILE_TYPE_INVALID | 422`。原因：原 14 项未覆盖目录项/设备文件，实现需要独立错误码区分「符号链接 #9」。
2. **§10 `AdminProblemDetail` 增加 `versions: AdminVersionSummary[]`**：详情返回完整版本列表；列表接口每项为空数组（前端据此避免 N+1 查询）。

### 可逆决策（P2）

- slug 模式 `^[a-z0-9][a-z0-9-]{0,63}$`；manifest 文件名模式 `tests/(子目录/)*文件名`（段内 `[A-Za-z0-9][A-Za-z0-9_.-]*`）。
- 标签按名 casefold upsert（全局标签池，无独立管理界面）。
- 公开详情对「不存在/草稿/私有/归档」统一 `PROBLEM_NOT_PUBLISHED` 404，不泄露存在性。
- `accepted_count/submission_count` P2 恒 0，P3/P4 接真实口径。
- `/languages` 接口按契约 §11 留待 P3（前端语言标签用本地映射 `cpp17→C++17`、`python3→Python 3`）。
- 上传限制默认值：ZIP 100 MiB、解压总量 512 MiB、单文件 16 MiB、2000 文件、500 测试点、压缩率上限 200（1 MiB 起步）、孤儿宽限期 24h。
- `markdown-it@15` 自带类型，故未安装 `@types/markdown-it`（避免重复声明冲突）；vitest 的 DOM 环境新增 dev 依赖 `jsdom@31`。
- 管理端上传成功后**立即**把测试集绑定到当前草稿（避免用户忘记保存导致发布校验失败）。
- WSL 内存上限写入 `%USERPROFILE%\.wslconfig`（`memory=2GB`、`swap=1GB`）：本机物理内存紧张时 WSL VM 申请默认 50% 会报 `ERROR_NO_SYSTEM_RESOURCES`，容器随之 `Exited(0)`。

### 已知问题（P2 新增）

- 前端 `index` chunk 仍 ~874 KB（element-plus 全量引入 + markdown-it/DOMPurify），构建告警保留，[可逆] 后续按需拆包。
- 浏览器走查控制台有 401/404/422 资源错误，均对应「匿名 me」「故意 404 详情」「坏包 422」的预期负向路径，无未捕获 JS 异常。
- 开发库保留多轮走查产生的 `p2-walk-*`/`p2-private-*`/`p2-badpkg-*` 与 `debug-*` 草稿题（仅开发环境，不进入仓库）。

## P2 独立审阅与修订计划

审阅基线为 `8e944b4`。审阅者复跑后端 112 项、前端 6 项测试和其余静态/构建门禁，均通过。新增审阅项如下。

| 编号 | 问题 | 审阅证据 | 状态 |
| --- | --- | --- | --- |
| P2-R1 | 测试文件目录与应用默认目录共享 | 测试环境覆盖改变数据库，存储目录保持相同 | ✅ 已修订（2026-11-06） |
| P2-R2 | GC 删除并发上传复用的内容 | 上传 201、套件行存在，GC 后目录消失 | ✅ 已修订（2026-11-06） |
| P2-R3 | 并发编辑改变已发布版本 | 发布与迟到 PATCH 均为 200，published 题面改变 | ✅ 已修订（2026-11-06） |
| P2-R4 | Markdown 清洗改写代码 | C++ include 头文件消失，小于号转为实体文本 | ✅ 已修订（2026-11-06） |
| P2-R5 | ZIP 名称冲突覆盖数据 | 同名条目被接受，Windows 大小写别名导致摘要与文件不一致 | ✅ 已修订（2026-11-06） |

P2-R1 依据配置和调用链核对，其余使用真实专用测试数据库、独立临时目录与受控交错复现。复现临时资源已清理。浏览器基础结果沿用执行者历史记录，本轮需补修订回归。

当前默认决策为每轮临时文件空间、跨进程存储写锁、Markdown 源文保真与渲染清洗、统一跨平台 ZIP 冲突策略。先按 AGENTS.md 更新必要契约，再由执行者实现并回填 A2R。完整实现与验收要求见 `P2_REMEDIATION_PLAN.md`。

## 下一步（P2 修订）

✅ 已完成 P2-R1 至 P2-R5，A2R 逐项回填，修订提交见对话交付（父提交 `8e944b4`）。下一步按 P3 Prompt 执行真实判题闭环。

## P2-R1–R5 修订实施记录（2026-11-06）

### 修订内容

| 编号 | 修订 | 关键实现 |
| --- | --- | --- |
| P2-R1 | 测试文件空间隔离 | `tests/envcheck.py` 新增 `prepare_test_storage`/`check_storage_isolation`/`cleanup_test_storage`；`tests/conftest.py` 在导入 app 前创建 `%TEMP%/oj-p2-testdata-<rand>/{run.json,testdata}` 并覆盖 `TEST_DATA_DIR`、`OJ_TEST_RUN_ID`、`STORAGE_LOCK_NAMESPACE`；每测试后清空本轮 `content/` 与 `tmp/` |
| P2-R2 | GC 与内容发布并发一致 | `app/storage.storage_write_lock`（PostgreSQL 会话级 advisory lock + 专用连接 + 异常解锁 + 同任务可重入）；上传、seed-demo、create_version、patch_version、publish_version、gc_test_data 接入；GC 锁内重查引用并保持到文件删除；`tmp_lease` 为跨进程路径级 advisory lock（GC 用 `pg_try_advisory_lock` 核验）；`atomic_publish` 复用前校验 `manifest.json` |
| P2-R3 | 发布版本并发不可变 | `_lock_problem`/`_lock_version`（`with_for_update()` + `populate_existing`）；PATCH/publish 锁后按数据库当前行判断 draft；`create_version` 以 Problem 行锁串行化单草稿 |
| P2-R4 | Markdown 源文保真 | 删除 `app/services/markdown.py` 与 bleach 依赖；PATCH 保存原始 Markdown；前端 `renderMarkdown`（markdown-it → DOMPurify）为唯一清洗入口 |
| P2-R5 | ZIP 条目与跨平台路径 | 建立字典/落盘前扫描全部 ZipInfo：NFC+casefold 归一化、重复 manifest/同名/大小写别名/尾随点空格/Windows 设备名/文件-目录前缀冲突；解压后逐文件重算大小/SHA256 交叉校验（`FILE_CONTENT_MISMATCH`） |

### 锁方案与顺序

- 锁对象：PostgreSQL 会话级 advisory lock（`pg_advisory_lock(hashtext(namespace))`），命名空间由 `settings.storage_lock_namespace` 统一（API/CLI 相同，测试每轮 `oj-test-<run_id>`）。
- 生命周期：上传在锁外接收/校验；锁内内容落位、TestSuite/TestCase/审计写入、`commit`；释放前显式 `pg_advisory_unlock` 并归还连接；异常路径同样解锁（进程异常退出则由会话结束自动释放）。
- 顺序：存储写锁 → Problem 行（`FOR UPDATE`）→ ProblemVersion 行（`FOR UPDATE`）→ TestSuite 行（读取/受存储锁保护）。同任务嵌套调用通过 ContextVar 深度计数避免自锁。
- GC：锁内读取候选 → 删除无引用套件行并提交 → 重新读取引用 → 删除超期且无引用内容目录 → 释放；DB 删除失败返回 `commit_failed=1` 并保留文件；活动租约跳过。

### 跨进程临时文件租约（补修，2026-11-06 第二轮）

- 机制：`tmp_lease(*paths)` 改为 **跨进程路径级 PostgreSQL 会话级 advisory lock**（`pg_advisory_lock(hashtextextended(<解析后绝对路径>, 0))`），多个路径在同一连接上加锁；`upload` 与 CLI `seed-demo` 改为 `async with storage.tmp_lease(zip_path, extract_dir)`。
- GC：对每个超期 tmp 条目调用 `tmp_is_active`（`pg_try_advisory_lock` 成功即无活动使用方并立即解锁；失败即仍有进程持租约 → 跳过）。API/CLI 进程与 GC 共用同一测试/业务数据库，路径键在进程间一致。
- 结束语义：持锁进程正常结束或异常退出时，PostgreSQL 会话结束自动释放锁，无需额外心跳/TTL；下一次 GC 按 `mtime + grace_hours` 规则回收。
- 回归：`test_cross_process_tmp_lease_blocks_gc`（独立子进程持租约 3s，本进程 `grace_hours=0` GC 保留文件；子进程正常退出后 GC 删除）与 `test_cross_process_tmp_lease_abnormal_exit_cleanup`（强杀持租约进程后 GC 删除）；原进程内 `test_active_tmp_lease_protected` 继续通过。

### 实际命令与结果（A2R）

```text
wsl -d Ubuntu -- bash -lc 'cd /mnt/d/Code/Python/fastapi-oj/deploy && docker compose -p fastapi-oj-test -f compose.test.yml up -d'
                                                             # 专用测试栈 healthy（15432/16379）
cd backend && uv run --frozen ruff check .                   # All checks passed!
uv run ruff format --check .                                 # 55 files already formatted
uv run mypy app                                              # Success: no issues found (40 files)
uv run python -u -m pytest -q                                # 149 passed, 1 skipped in 27.93s
                                                             # （原 112 + remediation 20 + package 8 + admin 2 + envcheck 8）
cd frontend && pnpm gen:api                                  # schema.d.ts 无 diff
pnpm test                                                    # 2 files / 11 tests passed
pnpm type-check && pnpm build                                # 通过
uv run python - <<'PY' ... 导出 docs/openapi.json ...        # 已再导出，schema 无变化
```

### 资源隔离与清理范围（P2-R1）

- 每轮测试父目录：`%TEMP%/oj-p2-testdata-<uuid>/`，含 `run.json`（`purpose=fastapi-oj-tests`、`run_id`、创建时间）与 `testdata/`。
- 业务目录解析优先级：进程环境 `TEST_DATA_DIR` > `backend/.env` > 默认 `backend/data/testdata`，比较发生在覆盖之前；相等/父子/链接别名重合一律在连接前拒绝。
- 清理条件：路径必须无链接重定向、位于系统临时目录内、不是文件系统根、与业务目录无重合、`run.json` 的 purpose/run_id 与本轮一致；全部满足才 `rmtree`，失败输出可定位残留路径。
- 数据库/Redis 仍为专用测试栈（`fastapi-oj-test` project，15432/16379，Redis logical DB 互异）；测试结束检查无 `oj-p2-testdata-*` 残留。

### 契约修改（P2-R）

1. §10 `statement_md`：由“Markdown，服务端清洗”改为“Markdown 原文（保存与返回均为源文；HTML 清洗由前端统一渲染入口完成）”。
2. §13.1 新增跨平台可移植性规则（大小写别名/重复 manifest/文件-目录前缀 → `DUPLICATE_PATH`；尾随点空格/设备名/空段/点段 → `PATH_INVALID`）。
3. §13.4 新增 #16 `FILE_CONTENT_MISMATCH`（落盘摘要与解压流不一致的完整性交叉校验，正常路径不可达）。

### 反向验证（修复前后差异）

| 编号 | 反向操作 | 旧行为复现 |
| --- | --- | --- |
| P2-R5 | 临时禁用 `_check_entry_collisions` | 重复 `tests/001.in` 被接受，落盘为最后一个条目内容 `9 9`，记录摘要与首个引用不一致 |
| P2-R3 | 临时替换 `_lock_version`（不刷新） | 已发布版本被迟到 PATCH 改写为「迟到编辑写入已发布版本」 |
| P2-R2 | 模拟旧无锁时序（引用快照后上传复用目录） | GC 继续删除刚被上传复用的内容目录 |
| P2-R4 | 用 `8e944b4` 的旧 `clean_markdown`（bleach 6.4.0）处理同一源文 | `#include <iostream>` 变为 `#include `、`1 < 2` 变为 `1 &lt; 2`、`vector<int>` 变为 `vector` |

### 历史数据只读核对

- dev 库（oj）：6 个发布版本、13 个草稿；仅 1 条 `#include` 命中为本次修复后的合法源文，无 `&lt;`/`&amp;` 污染；7 个测试集 manifest 全部存在，28 条 case 的大小/SHA256 与实际文件逐项一致。测试库（oj_test）为空。**无需恢复**；如后续发现受损历史源文，按可信原文或原 ZIP 重新上传（指纹去重）并绑定新版本。

### 浏览器回归（`%TEMP%\oj_p2r_walkthrough.py`，7/7 PASS）

| # | 操作 | 预期 | 实际 |
| --- | --- | --- | --- |
| R1 | 管理端新建公开题 | 进入详情 | PASS |
| R2 | 保存含 C++/XSS 的题面后刷新 | 编辑器源码含 `#include <iostream>` 与 `1 < 2 && 3 > 2` | PASS |
| R3 | 上传 A+B 数据包 | 报告通过、2 测试点 | PASS |
| R4 | 发布 | 状态已发布 | PASS |
| R5 | 匿名详情 | 代码文本保真、无 script/onerror/javascript: 链接 | PASS |
| R6 | 匿名访问私有题 | 统一 404 | PASS |
| R7 | 归档 | 状态已归档 | PASS |

截图 `%TEMP%\oj_p2r_walk\`（4 张）。环境：WSL2 Ubuntu（`memory=2GB`、`swap=1GB`）、dev 栈 5432/6379、`uv run python -m app --port 8000`、vite `http://localhost:5173`。

## P3 输入（对齐 `AI_EXECUTION_PROMPTS.md` 第 5 节）

基线 `52daa0f`（P2-R2 补修复核通过）。按第 5 节执行真实可恢复判题链路，验收 A3、A4：

1. 按锁定版本复核 go-judge v1.14.0 官方 API、鉴权、资源单位、缓存与二进制下载，构建固定 g++/Python 的 Linux 判题镜像并记录 digest 与挂载/seccomp 配置。
2. 语言 profile、judge client、编译与运行策略（受信 argv）。
3. `submissions`、`judge_runs`、`judge_case_results`、`outbox_events`、`language_profiles` 模型与迁移。
4. 提交接口在单事务中建立提交、初始 run 与发件箱事件，支持请求幂等。
5. Dispatcher 领取/投递发件箱（claim_token 防过期投递者覆盖）。
6. Worker 短事务领取、独立心跳、租约、attempt_token、逐点结果、原子发布。
7. token/exact 字节比较与非 UTF-8 stdout 处理。
8. 同一 attempt 编译一次，逐点运行，首个失败后后续 `SKIPPED`。
9. 基础设施有限重试、失效任务恢复、QUEUED 重投递、缓存失效重新编译。
10. 缓存清理、编译输出限制、CE / 用户程序失败 / SE 区分。
11. 只读评测进度与结果 API（`current_run` / `effective_run` 语义）。
12. 单次管理员重判（新 generation，事务内审计；仅当前代当前 attempt 可发布）。
13. 契约 §11 追加的 `GET /languages` 环境版本实值与 `/admin/judge-health`。

**范围边界**：Monaco 编辑器、完整刷题前端、草稿保存、提交详情轮询与练习榜归入 **P4**（A5）。P3 只交付最小可用的提交受理接口与只读结果查询接口，前端仅按需补最小联调入口，不做编辑器集成。

测试与交付要求：真实沙箱验证与测试替身验证分别报告并保存实际命令/结果（真实 Linux 集成测试单独标识）；测试替身只在测试环境使用；更新 A3/A4 清单与本文，保留可回退提交。

## P3 交付与实际验证（2026-11-06，实测）

### 交付物

| 交付项 | 位置 |
| --- | --- |
| 判题镜像 | `deploy/judge/Dockerfile`（go-judge v1.14.0 + Ubuntu 24.04 g++ 13.3.0 / Python 3.12.3）、`deploy/judge/mount.yaml`（只读工具链 + `/w`、`/tmp` tmpfs + `/proc`） |
| 判题 Compose | `deploy/compose.dev.yml` 新增 `judge`（privileged + `cgroup: host` + `-no-fallback` + `-file-timeout=30m` + Bearer 鉴权）与 `judge-proxy`（internal `judge_net` 与宿主回环的唯一转发入口） |
| 数据模型/迁移 | `backend/app/models/judge.py`（LanguageProfile、Submission、JudgeRun、JudgeCaseResult、OutboxEvent、IdempotencyRecord）、`migrations/versions/0003_judge_pipeline.py`（含 cpp17/python3 种子与部分索引） |
| 判题客户端 | `backend/app/judge/client.py`（`/run`、`/file` 上传/下载/删除/列表、`/version`、Bearer 鉴权、可重试错误分类） |
| 编译/运行策略 | `backend/app/judge/runner.py`（固定 argv、编译一次、逐点运行、`copyOutCached` 二进制 stdout、`ulimit -f` 输出上限、CE/RE/TLE/MLE/OLE/SE 映射、心跳/租约/attempt、原子发布、预算） |
| 比较器 | `backend/app/judge/compare.py`（tokens/exact 原始字节、ns→ms、MiB） |
| 发件箱/恢复 | `backend/app/judge/dispatcher.py`（`FOR UPDATE SKIP LOCKED` + claim_token 投递、过期租约回队、尝试上限 SE、长期 QUEUED 重投）、`backend/app/dispatcher.py` 进程入口 |
| Celery | `backend/app/tasks/judge.py`（`oj.judge_run`，仅传 run_id；soft 210s / hard 240s）、`celery_app.include` |
| 提交/读取 API | `backend/app/api/submissions.py`（POST/列表/详情/源码/历史 run）、`backend/app/api/admin_judge.py`（重判、judge-health）、`backend/app/schemas/submission.py` |
| 服务 | `backend/app/services/submission_service.py`（单事务 submission+run+outbox、幂等记录、配额/限流、重判代际与审计） |
| 前端 | 仅执行 `pnpm gen:api` 同步类型；Monaco/提交界面按范围边界留待 P4 |
| 契约 | `docs/API_CONTRACT.md` §10.4 `JudgeHealth`、§11 P3 项标记已实现 |

### 关键实现决策

1. **沙箱隔离拓扑**：go-judge 仅接入 `internal: true` 的 `judge_net`（无默认路由），宿主通过独立 `judge-proxy` 容器回环转发。真实程序实测无法访问外网、Docker 网关与应用内网，也无法读取宿主机/仓库路径。
2. **字节语义**：用户 stdout 重定向到沙箱内文件，`copyOutCached` 后由 `/file/{id}` 二进制下载，避免 REST Collector 对非 UTF-8 的文本化；输出上限由固定 `sh -c` 包装（`ulimit -f`）+ 文件长度双重判定 OLE。
3. **鉴权**：`-auth-token` 对 `/run`、`/file` 生效（`/version` 仅探活）；错误令牌返回 401，客户端归为可重试错误。
4. **幂等**：提交与重判共用 `idempotency_records`（`(user_id, scope, idempotency_key)` 唯一 + response JSONB），保证重放返回原响应；`submissions` 保留同键唯一约束作兜底。
5. **恢复**：租约 60s、心跳 10s 独立会话；Dispatcher 每 1s 投递、每 15s 扫描过期租约与长期 QUEUED；到期事件按 claim_token 条件标记；旧 attempt 的逐点结果在重新入队/领取时清理。

### 真实沙箱验证（`OJ_REAL_JUDGE=1`）

```text
wsl -d Ubuntu -- bash -lc 'cd /mnt/d/Code/Python/fastapi-oj/deploy && docker compose -f compose.dev.yml build judge'
docker compose -f compose.dev.yml up -d judge judge-proxy postgres redis
# 版本/镜像：
go-judge v1.14.0；g++ 13.3.0；Python 3.12.3；Linux 6.18.54.1-microsoft-standard-WSL2
cgroup v2 / Docker 29.9.3 / Ubuntu 24.04.1；image id sha256:ef9cf738d43e75f98c75476b299849a21c88776b25c614b17f8a718e5a004525
cd backend && OJ_REAL_JUDGE=1 uv run python -u -m pytest -q tests/test_judge_real.py
                                         # 25 passed in 34.48s
```

覆盖：C++ AC/WA/CE/TLE(CPU)/TLE(sleep)/MLE/OLE/RE(segv)/RE(exit)；Python AC/WA/CE/RE/TLE(loop)/TLE(sleep)；编译一次+缓存为空；重复消息仅一份发布；exact 非 UTF-8 `\xff` AC / `\xfe` WA；空输入/空输出/无末尾换行/400KB 输入/3MiB 输出；网络与文件隔离；fork/procLimit；tmpfs 写满后恢复；编译内存/墙钟限制；跨进程 Worker 被杀后恢复。

### 测试替身与单元验证

```text
cd backend && uv run python -u -m pytest -q tests/test_judge_units.py tests/test_submissions.py
                                         # 62 passed in 13.90s
cd backend && uv run python -u -m pytest -q
                                         # 211 passed, 26 skipped in 45.21s（25 项真实沙箱门禁 + 1 项符号链接权限）
```

覆盖：受理事务与提交失败回滚、幂等重放/冲突/缺键、私有题 404/语言/源码/配额/限流、公开与本人读取权限、AC/WA/TLE/MLE/OLE/RE + SKIPPED、CE 无逐点结果、编译日志截断、基础设施重试与第三次 SE、并发 claim、心跳续租与令牌丢失、过期租约恢复与旧结果清理、旧 attempt/旧 generation 拒绝发布、Dispatcher 失败重试/消息丢失重投、Redis 故障 fail-open、重判（重放/冲突/并发 409/新旧 effective/最终 SE 保留旧结果）、语言 profile 与健康接口、事务回滚。

### 真实端到端与故障演练

```text
# API→事务→outbox→Dispatcher→Celery→Worker→go-judge
POST /submissions → 202；轮询 QUEUED → COMPILING → FINISHED；verdict=AC；cases [(1,AC),(2,AC)]
GET /languages → cpp17 g++ 13.3.0 / python3 Python 3.12.3

# Redis 停机/恢复（docker stop/start deploy-redis-1）
提交仍 202；run 保持 QUEUED；Redis 恢复后 Dispatcher 重投，Worker 判为 AC（attempt=1）

# go-judge 重启（docker restart deploy-judge-1）
旧 fileId copyIn → 404 file not found（可重试）；新提交经完整链路 AC

# Worker 跨进程强制终止（test_real_worker_killed_mid_run_recovers）
子进程在测试点之间被杀 → 租约过期 → recover_once requeued=1 → 重跑 attempt=2 → AC
```

### 实际门禁

```text
cd backend && uv run --frozen ruff check .     # All checks passed!
uv run ruff format --check .                   # 通过
uv run mypy app                                # Success: no issues found (52 source files)
uv run python -u -m pytest -q                   # 211 passed, 26 skipped
cd frontend && pnpm gen:api && pnpm type-check && pnpm test && pnpm build
                                                # schema.d.ts 同步；11 passed；构建通过（chunk 体积告警同已知问题）
```

### 已知问题与边界

- go-judge `/version` 不受 `-auth-token` 保护（上游实现如此），仅用于健康探测；`/run`、`/file` 均鉴权。
- 被强制终止的 Worker 无法删除已创建的缓存 fileId；由 `-file-timeout=30m` 兜底，不影响结果正确性（新 attempt 重新编译）。
- `sh -c` 固定包装脚本用于输出重定向与 `ulimit`，脚本与可执行路径均由服务端定义，用户只提供语言与源码。
- 真实沙箱测试需要 WSL2 Docker 保活与 `OJ_REAL_JUDGE=1`；默认全量测试跳过这些用例并单独记录。
- Monaco、提交详情轮询、练习榜与个人页统计仍为 P4 范围。

### 下一步

P4：Monaco 集成、草稿、幂等提交按钮、详情轮询、源码/日志权限、练习榜与缓存重建（A5）。

## P3-R1–R4 审阅后修订（2026-11-06）

基线 `6cff64a`。本轮只改判题可靠性与发布预算，不改变既有接口 DTO；新增 `BUDGET_EXCEEDED` 契约错误码。

### 修订内容

| 编号 | 修订 | 关键实现 |
| --- | --- | --- |
| R1 | 最终发布锁后刷新 | 新增 `app/judge/locks.py`：`lock_submission` / `lock_run` 统一 `FOR UPDATE` + `populate_existing`；`_finish` 仅先读 submission_id 标量，再按 submission → run 顺序加锁；`claim_run`、`recover_once`、`_requeue_or_se` 同步使用同一锁顺序 |
| R2 | 逐点写入令牌复核 | `_write_case_result` 先锁 submission → run，锁后复核 attempt_token / state / current_run_id，再 INSERT/ON CONFLICT；移除无锁 SELECT 条件写入，旧 attempt 结果无法在令牌变更后落库 |
| R3 | Dispatcher 失败分支 | `_release_claim` 改为原子条件 UPDATE（`id + claim_token + published_at IS NULL`），新 claim 不会被旧失败覆盖；`_dispatch_backoff_seconds` 实现指数退避（1/2/4/8/16/30s 上限）+ `[0,1]s` 抖动，失败事件写入 `available_at`；大 attempt_count 先封顶指数再乘，避免 1025 次时 `OverflowError` |
| R4 | 发布前最坏运行预算 | 新增 `app/judge/budget.py` 与 publish 校验：`编译墙钟 + 测试点数 × 允许语言最大生效 wall + 开销余量`，超过 `JUDGE_TOTAL_BUDGET_SECONDS` 返回 422 `BUDGET_EXCEEDED`；已有发布版本不追溯阻断，新草稿发布重新校验 |

### 配置与契约

- `backend/app/core/config.py` / `.env.example`：新增 `JUDGE_BUDGET_OVERHEAD_SECONDS=5`、`OUTBOX_BACKOFF_BASE_SECONDS=1`、`OUTBOX_BACKOFF_MAX_SECONDS=30`、`OUTBOX_BACKOFF_JITTER_SECONDS=1`。
- `docs/API_CONTRACT.md`：§1.6 新增 `BUDGET_EXCEEDED`（422）；§10.1 publish 行与预算公式、已有发布题目处理规则。

### 新增回归（同步点/超时）

| 编号 | 用例 | 捕获的旧缺陷 |
| --- | --- | --- |
| R1 | `test_publish_after_lock_wait_uses_current_state`（锁前同步钩子并发置 FINISHED） | 旧代码复用锁前 `run_meta`，会覆盖已完成状态并发布旧 verdict |
| R2 | `test_case_write_rejects_token_changed_before_lock`（锁前令牌替换 → 0 行） | 旧 attempt 结果在令牌变更后仍可能落库 |
| R2 | `test_case_write_holds_locks_against_token_change`（锁后钩子 + `lock_timeout=200ms` + 5s `wait_for`） | 无锁写入与恢复/令牌变更交错，留下旧结果 |
| R3 | `test_release_claim_backoff_and_superseded`（新 claim 存在时旧释放返回 False） | 失败分支读取旧对象后覆盖新 claim |
| R3 | `test_failed_dispatch_does_not_clear_new_claim`（双 Dispatcher + threading Event + 6/10s 超时） | 并发失败释放清空新 claim |
| R3 | `test_dispatch_backoff_grows_and_caps` / `test_release_claim_backoff_and_superseded` | 失败后立即重试、无退避抖动 |
| R3 补修 | `test_dispatch_backoff_large_attempt_counts_stay_finite`（1025/10000/10^9 次） | `2**(attempt_count-1)` 溢出 `OverflowError` |
| R4 | `test_judge_budget.py` 3 项（公式、超预算发布、历史版本） | 超预算题目可发布，运行必然 SE |

### 实际命令与结果

```text
cd backend && uv run --frozen ruff check .      # All checks passed!
uv run ruff format --check .                     # 76 files already formatted
uv run mypy app                                  # Success: no issues found (54 source files)
uv run python -u -m pytest -q                    # 221 passed, 26 skipped in 57.83s
OJ_REAL_JUDGE=1 uv run python -u -m pytest -q tests/test_judge_real.py
                                                 # 25 passed in 32.77s
cd frontend && pnpm gen:api                      # schema.d.ts 无 diff
pnpm type-check && pnpm test && pnpm build       # 11 passed；构建通过
# 历史发布版本预算只读审计（dev 库）
uv run python <审计脚本>                          # published_versions=6 over_budget=0
                                                 # budget_seconds=180 overhead=5
```

### 修订后行为说明

- 锁顺序统一为 **submission → run**；行锁等待后全部以 `populate_existing` 的数据库当前值判断，不再使用锁前对象。
- Dispatcher 失败事件在指数退避窗口内不会被再次领取；新 claim 只能由自己成功或自身失败释放。
- 发布预算使用版本实际 `limits`（未设置字段回退语言 profile defaults）；允许语言为空/不可用仍先由 `VALIDATION_ERROR` 拦截。
- 历史已发布版本保持只读可访问与可重判；超出预算的历史版本需通过新版本调整限制或受控提高 `JUDGE_TOTAL_BUDGET_SECONDS`，不做追溯改写。

### R3 补修：退避计算溢出（2026-11-07）

- 缺陷：`_dispatch_backoff_seconds` 直接计算 `base * 2 ** (attempt_count - 1)`，`attempt_count=1025` 时 `2 ** 1024` 抛 `OverflowError`，Dispatcher 失败路径可能中断。
- 修复：先按 `ceil(log2(cap/base))` 求出封顶所需指数，`exponent = min(attempt - 1, max_exponent)` 后再乘；`base<=0`、`cap<=0`、`base>=cap` 分支直接封顶；最后统一叠加 `[0, jitter]` 抖动。`base/max/jitter` 配置语义不变。
- 回归：`test_dispatch_backoff_large_attempt_counts_stay_finite` 覆盖 1025、10000、10^9 次；jitter=0 时结果恒为 30.0，jitter=1 时恒在 `[30,31]`，`math.isfinite` 为真；base=2/max=10 时大次数恒为 10.0。
- 命令：Dispatcher 相关 6 passed；后端全量 221 passed / 26 skipped；ruff/format/mypy 通过。

### 提交

P3-R 修订提交 `022efeb`；退避溢出补修提交 `282b3c5`（父提交 `022efeb`）。复核通过后再进入 P4。

## P4 交付与实际验证（2026-11-07）

### 交付物

| 交付项 | 位置 |
| --- | --- |
| 真实练习统计 | `backend/app/services/stats.py`：公开口径（practice + public/published + effective AC）与本人口径（全部上下文） |
| 练习排行榜 | `backend/app/services/rankings.py`、`backend/app/api/rankings.py`、`backend/app/schemas/rankings.py`：事实 SQL、rank `1,1,3`、零通过、`include_zero`、15s Redis 缓存、`cache_hit/generated_at/rule_version` |
| 缓存重建/失效 | `backend/app/cli.py rebuild-rankings`；提交发布、题目发布/编辑/归档、账号禁用/启用后失效缓存 |
| 个人页去重通过 | `GET /users/{username}/solved`（契约 §11.1） |
| Monaco 编辑器 | `frontend/src/monaco.ts`、`frontend/src/components/CodeEditor.vue`（monaco-editor 0.52.2，C++/Python 高亮，worker 本地打包） |
| 刷题页 | `ProblemDetailView.vue`：语言切换、记住偏好、样例复制、本地草稿（用户/题目/语言/上下文隔离）、清空草稿、幂等提交 |
| 提交列表/详情 | `SubmissionListView.vue`（题目/用户/语言/状态筛选）、`SubmissionDetailView.vue`（2s 轮询→30s 后 5s、终态/隐藏/卸载/401 收敛、逐点/资源/编译日志/源码、重判提示） |
| 个人页/排行榜 | `ProfileView.vue`（公开统计、本人全部统计、去重通过题目）、`LeaderboardView.vue`（排行、同分、零通过开关、缓存标记） |
| 幂等与轮询 | `frontend/src/composables/submission.ts`（网络重试复用键）、`frontend/src/composables/runPolling.ts` |
| 依赖 | `frontend/package.json` / `pnpm-lock.yaml` 新增 `monaco-editor@0.52.2` |

### 关键决策

1. 草稿按方案 §3.3 保存在浏览器 `localStorage`（键含用户/题目/语言/上下文），不新增服务端草稿接口；清理只影响当前键。
2. 排行榜缓存保存完整已排序条目（含 rank），分页在内存完成；TTL 15s，发布/归档/禁用等入口显式失效，Redis 不可用时回源 PostgreSQL（`cache_hit=false`）。
3. 公开统计只取 `effective_run.verdict=AC` 的当前公开已发布练习题；本人统计含比赛上下文与私有题，用于个人页区分口径。
4. 轮询 2s 起步、30s 后 5s；`document.hidden` 暂停、可见立即恢复、组件卸载 `dispose`；401 停止并提示重新登录。
5. 幂等键在内容签名不变时复用；网络层失败自动重试一次，业务 4xx/5xx 不重试。

### 实际命令与结果

```text
cd backend && uv run --frozen ruff check .      # All checks passed!
uv run ruff format --check .                     # 80 files already formatted
uv run mypy app                                  # Success: no issues found (57 source files)
uv run python -u -m pytest -q                    # 229 passed, 26 skipped in 53.39s
OJ_REAL_JUDGE=1 uv run python -u -m pytest -q tests/test_judge_real.py
                                                 # 25 passed in 33.21s
cd frontend && pnpm gen:api                      # schema.d.ts 同步 /users/{username}/solved 与 rankings
pnpm type-check && pnpm test && pnpm build       # 22 passed；构建通过（Monaco chunk 2.29MB 警告）
```

### 浏览器真实刷题闭环

```text
环境：Playwright Chromium；Vite http://localhost:5173；API 8000；Celery + Dispatcher + 真实 go-judge
流程：注册 p4e2e… → 题库进入 A+B → Monaco 输入 C++ → 提交 → /submissions/4 → 轮询 FINISHED/AC
      → 源码可见 → 提交列表含 #4 → /profile solved=1 → /rankings 含该用户
      → 390×844 手机视口题面与编辑器可用
截图：1-problem-editor、2-submission-detail、3-submissions、4-profile、5-leaderboard、6-mobile-problem
日志：POST /submissions 202 → dispatcher_delivered count=1 → Celery oj.judge_run published
```

### 已知问题与边界

- Monaco 编辑器 chunk 约 2.29MB（gzip 588KB），构建仅有 chunk 体积告警；后续可按语言懒加载优化。
- 排行榜缓存为 15s TTL + 显式失效；Redis 故障时回源，`cache_hit=false`，不影响正确性。
- 浏览器走查账号与提交保留在 dev 库；真实沙箱测试仍需 `OJ_REAL_JUDGE=1` 与 WSL2 Docker。
- 比赛上下文统计字段已在后端预留并过滤，P5 比赛榜将复用同一 effective 结果口径。

### 下一步

当前先执行 P4-R1 至 P4-R4 与 A5R。通过复核后进入 P5 比赛模型、报名、时间窗、ACM 榜单与赛后回顾（A6）。

### 提交

P4 提交见交付说明（父提交 `282b3c5`）。

## P4 审阅与修订入口（2026-11-07）

审阅基线为 `839f60c`。审阅者复跑后端 **229 passed / 26 skipped**、真实沙箱 **25 passed**、前端 **22 passed**，静态检查、类型生成与构建通过。补充组件测试和真实数据库/Redis 并发验证确认以下四项待修订问题。

| 编号 | 已确认行为 | 修订验收 |
| --- | --- | --- |
| P4-R1 | 编辑后在 400ms 自动保存前切换语言，返回时恢复旧草稿或模板，最新源码丢失 | 旧上下文先保存，定时器归属明确，组件交互回归 |
| P4-R2 | dispose/start 后旧 FINISHED 停止新轮询；详情路由为 #2 时，迟到响应将标题改为 #1 | 请求代次与上下文保护，详情/源码组件回归，降频时点按契约为 60s |
| P4-R3 | 管理员公开个人页与 solved 接口返回 200 及 AC 统计，与普通启用账号资格不一致 | 公共入口统一资格，本人能力通过 /users/me 提供 |
| P4-R4 | 归档提交并失效缓存后，旧查询回填 solved=1；后续缓存命中，数据库事实为 0，TTL 仍有 15s | 跨进程缓存代次或等价原子机制，失效/重建/清空竞态回归 |

完整执行入口为 `P4_REMEDIATION_PROMPT.md`，配套验收为 A5R。本轮修订已执行完成，交付记录见下节；当前状态为等待复核。

审阅复现文件位于系统临时目录，名称为 `oj_p4_review_frontend.spec.ts`、`oj_p4_review_vitest.config.ts` 和 `oj_p4_review_backend.py`。执行者将关键场景纳入仓库正式测试，复现文件用于核对具体时序。

## P4-R 修订交付（2026-11-07，等待复核）

修订基线 `839f60c`（父提交 `282b3c5`）。R1–R4 四项已完成，A5R 已逐项回填。

### 修复位置与方式

| 编号 | 修复方式 | 代码位置 |
| --- | --- | --- |
| R1 草稿切换 | 语言/题目/身份/卸载前按旧键快照保存；自动保存定时器捕获 `(key, source)`；异步题面用代次 + slug 守卫；草稿键格式保持兼容 | `frontend/src/views/ProblemDetailView.vue`、`frontend/src/composables/drafts.ts`、`ProblemDetailView.spec.ts`、`drafts.spec.ts` |
| R2 请求生命周期 | 轮询/详情/源码各自代次；旧成功、旧错误、旧 `finally` 失去写入资格；当前代单一在途；隐藏暂停/可见恢复；降频阈值 60s → 5s | `frontend/src/composables/runPolling.ts`、`views/SubmissionDetailView.vue`、`runPolling.spec.ts`、`SubmissionDetailView.spec.ts` |
| R3 公开资格 | 公开个人页/统计/solved 统一 `role=user && status=active`；管理员/禁用/不存在 404；`/users/me` 支持两种角色；管理员“我的”走 `/users/me`，`/users/:username` 对管理员目标仍 404 | `backend/app/api/users.py`、`frontend/src/views/ProfileView.vue`、`ProfileView.spec.ts`、`API_CONTRACT` §3.1/§8/§11.1 |
| R4 缓存一致性 | 共享 Redis 随机 generation + `rankings:practice:v1:g:<token>` 版本化键；失效在提交后推进代次；旧格式按未命中并删除；Redis 故障回源 | `backend/app/services/rankings.py`、`backend/tests/test_stats_rankings.py` |

### 实际命令与结果

```text
cd backend
uv run --frozen ruff check .                     # All checks passed!
uv run --frozen ruff format --check .            # 80 files already formatted
uv run --frozen mypy app                         # Success: no issues found in 57 source files
uv run --frozen python -u -m pytest -q           # 237 passed, 26 skipped
$env:OJ_REAL_JUDGE='1'; uv run --frozen python -u -m pytest -q tests/test_judge_real.py
                                                 # 25 passed

cd frontend
pnpm gen:api                                     # 重新生成 schema.d.ts，无 diff
pnpm test                                        # 8 files / 47 tests passed
pnpm type-check                                  # 通过
pnpm build                                       # 通过（Monaco chunk 2.29MB 告警）
```

反向验证（临时回退 → 新增回归失败 → 恢复 → 通过）：R1 移除切换语言前保存 → 2 failed；R2 移除成功路径代次判断 → 旧代 FINISHED 用例失败；R3 移除 `role != user` → 管理员公共页 200 导致失败；R4 改回“只删当前键” → 旧快照回填 `solved=1` 失败。

### R2 卸载边界补修（基线 `aaf913b`）

- 问题：`SubmissionDetailView` 卸载只调用 `disposePoll()`；初始详情或源码请求仍挂起时，迟到成功仍会写入状态并在 RUNNING 时重新 `startPoll`，触发卸载后的新请求。
- 修复：新增组件级 `disposed`，`isCurrentRoute` 同时校验 `!disposed`；`onBeforeUnmount` 置 `disposed=true`、`loadGeneration += 1` 并 `disposePoll()`，使初始详情、源码与轮询的迟到成功/错误/finally 全部失去资格。
- 回归：`SubmissionDetailView.spec.ts` 卸载边界 3 项——初始详情挂起后卸载、迟到 RUNNING 不再请求（补修前实测 2 次，修复后 1 次）；迟到错误不重试；挂起源码迟到不产生新请求。
- 结果：该文件 6 passed；前端全量 8 files / 47 passed；type-check、build 通过；后端未改动，仍为 237 passed / 26 skipped、真实沙箱 25 passed。

### 关键决策（可逆）

1. 缓存采用共享 Redis 随机令牌作为代次，而非自增计数：Redis 清空/重启后旧代不会与新代复用；旧代键依赖 15s TTL 自然过期，不做显式清理。
2. 旧格式 `rankings:practice:v1` 按安全未命中处理，并在首次初始化代次时删除；不在读路径做格式迁移。
3. 轮询默认 2s，持续 60s 后降为 5s（原 30s 实现与文档同步对齐契约）。
4. 管理员资料只在 `/profile`（`/users/me`）展示；`/users/:username` 始终按公共目标资格判断，管理员目标返回 404。
5. 前端新增 `@vue/test-utils@2.4.6`，Vitest 使用 `@vitejs/plugin-vue` 挂载真实 SFC；后端依赖与 `uv.lock` 不变。

### 浏览器真实验证

```text
环境：Playwright Chromium；Vite http://localhost:5173；API 8000；Dispatcher；Celery --pool=solo；真实 go-judge（deploy-judge-1 healthy）
脚本：%TEMP%\oj_p4r_walkthrough.py；截图 14 张：%TEMP%\oj_p4r_walk\
结果：30/30 PASS；真实提交 #8 FINISHED/AC；第二道公开题 problem_id=24
覆盖：语言即时切换、站内切题、退出登录换账号草稿归属、真实 AC 与源码/资源、提交列表、
      普通用户管理员个人页、管理员公共入口 404、账号禁用/启用与题目私有/公开后的榜单重算、
      RUNNING 详情隐藏暂停/可见恢复/卸载与终态停止、390×844 手机视口
```

### 已知边界

- 旧代缓存键在 TTL 内仍可能存在，但当前代读取不会命中；高内存压力下依赖 15s TTL 过期。
- 详情/源码“反向返回”以组件级确定性回归为主要证据；浏览器仅补充可见性收敛的可见行为。
- 浏览器复用既有 dev 账号（注册限流 5 次/小时/IP）；验证产生的账号、题目、提交保留在 dev 库。
- Monaco chunk 2.29MB（gzip 588KB）体积告警仍在，与 P4 已知边界一致。

### 仓库外环境与复核条件

- WSL2 Docker 已重启并运行 dev/test 两套 PostgreSQL/Redis 与真实 go-judge；本轮额外启动了 API、Dispatcher、Celery、Vite 进程。
- 复核需保持 WSL2 Docker Engine 与上述进程可用；真实沙箱仍需 `OJ_REAL_JUDGE=1`。
- P4-R 提交 `aaf913b` 可回退到 `839f60c`；R2 卸载边界补修提交见交付摘要（父提交 `aaf913b`）；工作区规划文档改动保留。

### 下一步

复核通过后进入 P5 比赛模型、报名、时间窗、ACM 榜单与赛后回顾（A6）。

## P5 交付与实际验证（2026-11-07）

基线 `1d44e71`。P5 个人 ACM 比赛闭环完成，A6 已逐项回填。

### 交付物

| 交付项 | 位置 |
| --- | --- |
| 比赛模型与迁移 | `0004_contests`：`contests`、`contest_problems`、`contest_registrations`；`judge_runs` 增加 SE 确认字段 |
| 比赛服务 | `app/services/contest_service.py`：管理创建/编辑/发布/取消、报名、题面权限、比赛提交受理 |
| 比赛 API | `app/api/contests.py`：列表/详情/报名/题面/提交/比赛提交详情与源码/榜单 |
| 管理端比赛 | `app/api/admin_contests.py`：管理列表/详情/编辑/发布/取消 |
| ACM 榜单 | `app/services/contest_standings.py`：事实查询、首次 AC 与罚时、pending/SE/provisional、版本化缓存、CLI 重建 |
| SE 确认 | `POST /admin/judge-runs/{id}/acknowledge-system-error`，保存操作者/时间/原因并保留原始 verdict |
| 前端 | `src/api/contests.ts`；比赛列表/详情/题面/榜单/提交/提交详情；管理端列表/详情；路由与导航 |
| 契约 | `API_CONTRACT.md` §7.4 管理端比赛、§7.5 SE 确认，§7.2 比赛提交详情/源码；比赛提交隔离于通用提交接口 |

### 关键决策

1. 时间窗用比赛行锁 + `clock_timestamp()`：锁后 `populate_existing` 刷新配置，锁等待跨截止时间按实际数据库时间拒绝。
2. 幂等重放在窗口校验之前；截止后同键同内容重放返回原 202 结果。scope 固定 `submit.contest`，请求哈希包含比赛、题目标号、语言与源码。
3. 比赛提交固定绑定 `contest_problem.problem_version_id`；管理员测试提交 `is_official=false` 且无需报名；禁用账号从榜单过滤。
4. 榜单从提交事实聚合：按 `(submitted_at, submission_id)` 取最早 effective AC；WA/TLE/MLE/OLE/RE 计罚，CE/SE 单独统计；pending 读 current run。
5. 榜单缓存为每场比赛独立 Redis generation + 版本化键，TTL 15s；发布/重判/SE 确认后失效，`rebuild-contest-standings` 可重建。
6. 通用 `/submissions` 与 `/submissions/{id}` 不暴露比赛提交；比赛详情/源码必须走 `/contests/{id}/submissions/{id}`。

### 实际命令与结果

```text
cd backend
uv run --frozen ruff check .                     # All checks passed!
uv run --frozen ruff format --check .            # 88 files already formatted
uv run --frozen mypy app                         # Success: no issues found (63 source files)
uv run --frozen python -u -m pytest -q           # 254 passed, 26 skipped
$env:OJ_REAL_JUDGE='1'; uv run --frozen python -u -m pytest -q tests/test_judge_real.py
                                                 # 25 passed

cd frontend
pnpm gen:api                                     # 重新生成 P5 比赛类型
pnpm test                                        # 9 files / 50 tests passed
pnpm type-check                                  # 通过
pnpm build                                       # 通过（Monaco chunk 2.29MB 告警）
```

### 浏览器比赛演练

```text
环境：Playwright Chromium；Vite 5173；API 8000；Dispatcher；Celery --pool=solo；真实 go-judge
比赛：contest_id=1（进行中，A/B/C 三题）；contest_id=2（未开始）
账号：p4r1794019184、p4r1794019373、p4probe1794018968 + walkadmin
结果：13/13 主流程 + 3/3 管理端检查通过
排名：u1 rank1 solved3 penalty554s；u3 rank2 703s；u2 rank3 1843s；provisional=false；admin/测试提交不入榜
截图：%TEMP%\oj_p5_walk\ 10 张（提交详情、比赛列表/详情/未开始、提交列表、榜单、
      管理员测试提交、管理列表/发布/取消）
```

### 已知边界

- Celery 发布后的缓存失效日志可能出现 `Event loop is closed`（既有 P4 边界）；比赛榜单依赖 15s TTL 或 `rebuild-contest-standings` 收敛。
- 榜单页面需手动刷新；未实现管理端 SE 人工确认 UI（API 已提供）。
- 比赛提交详情轮询与用户多端并发未纳入浏览器演练；已由组件与后端回归覆盖。
- 演练账号、比赛与提交保留在 dev 库；dev 数据库已应用 `0004_contests`。

### 仓库外环境与复核条件

- WSL2 Docker dev/test 栈与真实 go-judge 运行中；本轮重启了 API、Dispatcher、Celery、Vite。
- 复核需保持上述服务可用；真实沙箱仍需 `OJ_REAL_JUDGE=1`。
- P5 提交可回退到 `1d44e71`；工作区规划文档改动保留。

### 下一步

复核通过后进入 P6 运维管理（A7）：管理概览、重判与审计、缓存/临时文件清理、备份恢复与故障诊断。

## P5 独立复核与补修入口（2026-11-19）

复核基线 `b625864`，父提交 `1d44e71`。后端 254 通过、26 跳过，Ruff、格式检查和 mypy 通过。前端 50 通过，类型检查和构建通过。真实沙箱定向运行 21 项后全部通过，另外 4 项未选中。固定 `end_at` 的 PostgreSQL 行锁回归通过，取锁后按数据库当前时间拒绝过期受理。

独立复核复现了新受理和终态 SE 未刷新热榜、连续 Worker 任务循环中的 Redis 连接失效、重建回填旧快照、首次 AC 后漏计、赛中报名未刷新题目六个问题。普通截止后同账号重放通过，当前身份与比赛访问授权的覆盖仍待补齐。

补修与验收依据见 [P5_REMEDIATION_PLAN.md](P5_REMEDIATION_PLAN.md) 和 A6R。原始浏览器证据见 A6。

## P5-R 补修实现与验证（2026-11-19）

修订基线 `b625864`，父提交 `1d44e71`。以下按方案第 2–7 节记录了五项修订、实际命令和结果。

### 已完成改动

| 组 | 位置 | 说明 |
| --- | --- | --- |
| R1 榜单失效 | `app/services/contest_service.py`、`app/judge/runner.py`、`app/api/contests.py`、`app/api/admin.py`、`app/cli.py` | 受理提交、报名/取消报名、账号禁用/启用提交后推进代次；CE/终态 SE/重试耗尽 SE 均在实际写入后失效，旧 run 失权返回 lost 不失效；普通重试不增量变化。 |
| R1 Worker 连接 | `app/core/redis_client.py`、`app/tasks/judge.py` | Redis 客户端按事件循环归属；`run_in_owned_loop` 每任务自有循环，退出前归还 Redis 与数据库池连接。`cache_invalidate_probe` 复用同一入口用于真实 Worker 验证。资源按任务拥有的方案要求当前部署的 `--pool=solo`、`worker_prefetch_multiplier=1`（与现有配置一致）；若改为线程/协程池需改为每子进程长循环方案。 |
| R2 一致快照 | `app/services/contest_standings.py` | 先取代次，再用 REPEATABLE READ 独立只读事务重读比赛与事实；写入前复核代次；GET 与 CLI 共用 `fact_snapshot`。 |
| R3 状态计数 | `app/services/contest_standings.py` | 首个 effective AC 决定计分与罚时；状态计数扫完整组提交；pending 按提交、CE 按有效 CE、SE 按 current SE；确认后仍保留 SE 计数。 |
| R4 赛中报名 | `frontend/src/views/ContestDetailView.vue` | 报名成功后校验路由/代次/身份，更新状态并重取题目；清除旧提示；失败保留已报名并给出重试；连点、切路由、卸载均由代次隔离。 |
| R5 截止与重放 | `app/services/contest_service.py`、`docs/API_CONTRACT.md` §1.7/§7.3 | 所有幂等命中路径共用 `_authorize_replay`（当前比赛状态、账号资格、历史提交可读性）。取消返回 409，草稿或不可读返回 404。正常重放沿用原受理记录和该比赛当前缓存代次。跨比赛冲突待收尾补修。 |

契约变更属于行为说明补充（幂等重放授权顺序、取消口径），OpenAPI 结构未变，前端生成类型无需更新。

### 实际验证记录

| 检查 | 命令与结果 |
| --- | --- |
| 后端静态 | `uv run --frozen ruff check .` → All checks passed；`ruff format --check .` → 88 files already formatted；`mypy app` → Success: no issues found in 63 source files。 |
| 前端 | `pnpm test` → 10 files / 56 tests passed（新增 `ContestDetailView.spec.ts` 6 项）；`pnpm type-check` → 通过；`pnpm exec vite build --outDir dist-p5r` → ✓ built in 2.04s（Monaco 体积告警仍在）。原 `pnpm build` 因沙箱安全策略阻止清空既有 `dist/assets`（143 文件）而未执行，改用全新输出目录验证产物，构建产物移出仓库。 |
| 后端全量（非目标栈） | 临时回退栈执行 `python -m pytest -q` → 244 passed、26 skipped、27 failed。失败集中在临时 Redis 5 不支持 redis-py 8 的 `HELLO 3`（限流、缓存、Celery、榜单相关），以及新增 DB 回归用例；不能作为 A6R 通过证据。 |
| 实跑通过的新增用例 | `test_board_refreshes_after_accept`、`test_terminal_se_invalidates_contest_board`、`test_stale_run_does_not_advance_generation`。 |
| 修订前证据 | 复核方临时用例 `test_p5_review_probe.py`/`ContestDetailReviewProbe.spec.ts` 记录的六项故障现象；本轮按同一输入与断言重建到仓库测试（`tests/test_p5_remediation.py`、`frontend/src/views/ContestDetailView.spec.ts`）。 |

### 环境限制与待复核项

- 当前会话的 WSL/Docker 命令被安全策略拦截，无法启动方案指定的 `compose.test.yml` 隔离 PostgreSQL 17 / Redis 7 与真实 go-judge 栈；也没有可用的浏览器服务栈。
- 曾尝试在临时目录用嵌入式 PostgreSQL 16.2 + Windows Redis 5 建立回退栈：Redis 5 与 redis-py 8.1.0 的 RESP3 握手不兼容，导致限流与缓存失败；该回退栈已按用户指示停止，不再重启。
- 因此真实 Worker 连续任务、真实沙箱、浏览器赛中报名走查、后端全量在目标栈的结果均待独立复核；A6R 与 A4 对应条目按实际状态记录，未勾选为通过。
- 工作区规划文档（A6R 章节、P5 补修方案、实施入口）在修订基线前已存在，均保留并继续更新；未删除用户改动。

### 下一步

交付 P5-R 等待独立复核。复核环境按 `P5_REMEDIATION_PLAN.md` 第 7 节启动隔离栈后，优先复跑 `tests/test_p5_remediation.py`、`tests/test_p5_worker.py`、真实沙箱与浏览器中报名走查，并回填 A4/A6R；通过后进入 P6。

## P5-R 独立复核与收尾入口（2026-11-19）

复核基线为 `adae713`，父提交 `b625864`。复跑前端 56 项、类型检查、临时输出目录构建、后端 Ruff／格式检查／mypy 均通过。在内存中导出的 OpenAPI 与仓库文件一致。

定向验证确认同题两条待判时个人计数仍为 1，同账号跨比赛复用幂等键时返回 404，测试助手 `_counts()` 运行时抛出 `TypeError`。源码复核确认 Dispatcher 落库 `LEASE_EXHAUSTED` 后未推进竞赛榜缓存，重试耗尽和取消后重放的夹具未命中各自待测路径。

本轮尝试启动目标 WSL2 栈，创建 VM 时返回 `ERROR_NO_SYSTEM_RESOURCES`，因此目标 PostgreSQL／Redis 后端全量、实际判题 Worker 连续任务、真实沙箱和浏览器报名仍待验。上一轮停止的临时回退栈保持关闭。

收尾方案与完整执行 Prompt 见 [P5_REMEDIATION_FOLLOWUP.md](P5_REMEDIATION_FOLLOWUP.md)，新增 A6R.7 记录本轮补修要求。

## P5-R 收尾补修实现与验证（2026-11-19）

基线 `adae713`，父提交 `b625864`。按 A6R.7 与仍待验的 A6R 条目完成以下收尾。

### 已完成改动

| 项 | 位置 | 说明 |
| --- | --- | --- |
| 个人待判 | `app/services/contest_standings.py` | 抽出纯计分 `score_entries`；每条未终态正式提交累加个人 `pending_count`，题目状态仍按题维护；全榜口径不变。 |
| Dispatcher 租约耗尽 | `app/judge/dispatcher.py` | `recover_once` 在锁后写 `FINISHED/SE/LEASE_EXHAUSTED` 时收集受影响比赛，事务提交后去重推进代次；普通回队与重复扫描不推进。 |
| 跨比赛幂等冲突 | `app/services/contest_service.py`、`docs/API_CONTRACT.md` §7.3 | `_handle_replay` 统一三个命中入口：先目标比赛授权，异哈希 409 冲突（不读旧记录），同哈希才校验归属并返回 202。 |
| 提交事务回滚分支 | `app/services/contest_service.py` | 失败前保存 `user_id`/`contest_id` 标量；回滚后按标量查幂等记录，命中则显式异步重读账号再走重放授权与哈希校验；未命中抛回原 `IntegrityError`。 |
| 回归夹具 | `tests/test_p5_remediation.py`、`tests/test_p5_worker.py` | `_counts()` 改显式查询；重试耗尽从 `judge_max_attempts - 1` 开始；取消后重放用原受理账号；报名/取消/禁用/启用逐动作比较代次并核对榜单效果；新增 Dispatcher、跨比赛冲突、CSRF、账号禁用等用例。 |
| 真实 Worker | `tests/test_p5_worker.py` | 新增 `test_same_worker_processes_two_real_judge_runs`：API → Dispatcher → 隔离队列 → 同一 solo Worker → go-judge → 两次终态/代次/分数；保留 Redis 探针。 |
| 纯函数单测 | `tests_unit/test_contest_scoring.py` | 不依赖 PostgreSQL，覆盖 A6R.7 计分固定输入。 |

### 实际验证记录

| 检查 | 命令与结果 |
| --- | --- |
| 后端静态 | `ruff check .` → All checks passed；`ruff format --check .` → 92 files already formatted；`mypy app` → Success: no issues found in 63 source files。 |
| 纯逻辑单测 | `python -m pytest -q tests_unit` → **10 passed**：计分 7 项（首 AC 后 CE/SE/两条待判、未通过题、重判旧 effective AC、确认 SE、同刻排序、非正式过滤）+ 回滚分支 3 项（无记录保留原异常、命中记录用重读账号重放、账号缺失 401）。 |
| 测试收集 | `pytest --collect-only -q tests/test_p5_remediation.py tests/test_p5_worker.py` → 26 项，无导入/夹具错误。 |
| 前端 | `pnpm test` → 10 files / 56 tests passed；`pnpm type-check` → 通过；`pnpm exec vite build --outDir <temp>` → ✓ built in 1.75s（Monaco 体积告警仍在）。OpenAPI 导出与 `pnpm gen:api` 无差异。 |
| 目标栈可用性 | `127.0.0.1:15432`/`16379` 均未监听；WSL/Docker 仍被安全策略拦截。按指示未启动 PostgreSQL 16/Redis 5 回退栈。 |

### 待验项

- 后端定向与全量（`test_p5_remediation.py`、`test_contests.py`、`test_submissions.py`、`test_judge_units.py`）未在目标隔离栈执行。
- `test_rollback_replay_uses_scalar_ids_and_returns_original_202`（真实 idempotency_records 唯一约束触发 commit 冲突后返回原 202）与 `test_rollback_without_record_reraises_original_integrity_error`（无记录保留原异常）已写并通过收集，未在目标栈执行。
- Dispatcher 租约耗尽、跨比赛冲突、重放拒绝、固定截止行锁等数据库用例仅完成静态与收集检查。
- `test_same_worker_processes_two_real_judge_runs` 与 `test_judge_real.py` 需 `OJ_REAL_JUDGE=1` + 真实 go-judge + 隔离 Redis/Celery 队列，未执行。
- 赛中报名浏览器走查未执行。
- 已停止的临时回退栈保持关闭；未改动宿主全局配置。

### 下一步

交付收尾补修提交，等待独立复核。复核环境启动目标栈后按 `P5_REMEDIATION_FOLLOWUP.md` §6 依次跑定向、全量、真实沙箱/Worker 与浏览器走查，回填 A4/A6R.7；通过后进入 P6。

## P5-R 独立验收与收尾（2026-11-19）

基线为 `45635dc`。独立复核在标准隔离栈发现三处测试夹具问题，收尾提交合入已验证的修正。

- `test_dispatcher_lease_exhaustion_refreshes_and_keeps_effective` 在直接写入重判夹具后推进比赛缓存代次，再预热处于待判的榜单。调用实际 Dispatcher 验证租约耗尽再次刷新榜单，保留旧有效 AC。
- `test_rollback_replay_uses_scalar_ids_and_returns_original_202` 将响应完整 JSON 与原受理响应比较，按契约保留字符串编号。真实 PostgreSQL 唯一约束冲突回滚后返回原 202，提交、run、outbox 行数一致。
- `test_real_worker_handles_two_sequential_tasks` 通过 `run_in_owned_loop` 在运行中的循环创建 Redis 客户端并验证连通，探针与真实判题的证据独立记录。

| 检查 | 命令与实际结果 |
| --- | --- |
| 后端全量 | `uv run --frozen python -u -m pytest -q --tb=short --show-capture=no tests tests_unit`，289 passed、27 skipped，已包含纯计分与回滚单测 |
| 真实沙箱与 Worker | 设置 `OJ_REAL_JUDGE=1`，运行 `uv run --frozen python -u -m pytest -q --tb=short --show-capture=no tests/test_judge_real.py tests/test_p5_worker.py::test_same_worker_processes_two_real_judge_runs`，26 passed。同一 Worker 两条正式提交均 AC，各自推进缓存代次，解题数 1 → 2 |
| 后端静态 | `uv run --frozen ruff check .`、`uv run --frozen ruff format --check .`、`uv run --frozen mypy app` 通过，92 文件格式正确、63 源文件类型检查通过 |
| 前端 | `pnpm test` 56 passed。`pnpm type-check` 与 `pnpm exec vite build --outDir <临时目录>` 通过，Monaco 体积告警依旧 |
| 接口生成 | `create_app().openapi()` 与仓库 OpenAPI 一致。`pnpm exec openapi-typescript ../docs/openapi.json -o <临时文件>` 的结果与 `schema.d.ts` 一致 |
| 浏览器 | 独立复核 `45635dc` 时用 Chromium headless 和隔离栈实测。赛前仅显示数量。赛中报名 201 后原页显示题目，进入题面并用 Monaco 提交得到 202、跳转提交详情。本次收尾只修改测试与文档，沿用该证据 |

使用 WSL2 Docker 的隔离 PostgreSQL 17、Redis 7 和 go-judge。环境一度退出，恢复目标容器并让 WSL 保活后顺序完成验证。临时 PostgreSQL 16／Redis 5 回退栈保持关闭。

A4 的比赛截止重放和 A6R 已回填。A4 的批量重判条目由 P6 完成。下一阶段使用 P6 运维管理 Prompt，重点是判题状态与积压诊断、受限批量重判及审计、备份恢复演练。

## P6 运维管理交付（2026-11-20）

基线 `ac77937`。按 AI_EXECUTION_PROMPTS §8 完成判题队列诊断、受限批量重判与审计、保留清理、备份恢复与榜单重建。

### 已完成改动

| 交付 | 位置 | 说明 |
| --- | --- | --- |
| 数据模型与迁移 | `app/models/ops.py`、`migrations/versions/0005_ops.py` | `rejudge_batches`、`rejudge_batch_items`；失败项可引用不存在的提交，故不设 submissions 外键 |
| 概览与诊断 API | `app/api/admin_ops.py`、`app/services/ops.py` | `GET /admin/overview`（队列/SE/最久等待/go-judge 探测）、`GET /admin/audit-logs`、`GET /admin/judge-runs` |
| 受限批量重判 | `app/services/ops.py`、`app/services/submission_service.py` | 单次默认上限 50、分钟限流、`rejudge.batch` 幂等、逐项 savepoint、失败项错误码、审计、提交后按比赛失效；单次重判复用 `create_rejudge_run` |
| 榜单重建 API | `app/services/ops.py` | 练习榜与比赛榜管理入口，写 `rankings.rebuild` 审计 |
| 保留与清理 | `app/cli.py`、`app/core/config.py`、`.env.example` | `cleanup [--dry-run]` 清理过期会话、编译日志、审计；保留期可配置；`gc-test-data` 沿用 |
| 备份恢复 | `deploy/backup/backup.sh`、`restore.sh`、`docs/OPERATIONS.md` | SHA256 清单、pg_dump 自定义格式、测试数据归档、目标空库检查、`pg_restore --single-transaction`、storage_key 引用核对、恢复后重建指引 |
| 管理前端 | `frontend/src/api/adminOps.ts`、`views/admin/AdminOpsView.vue`、router/nav | `/admin/ops`：概览卡片、最近 SE、批量重判、榜单重建、审计分页 |

### 实际验证

| 检查 | 命令与结果 |
| --- | --- |
| 后端静态 | `ruff check .` → All checks passed；`ruff format --check .` → 98 files；`mypy app` → 67 源文件通过 |
| 后端全量 | `python -m pytest -q -o tmp_path_retention_count=100` → **284 passed、27 skipped，246.23s**（PostgreSQL 17.6 + Redis 7.4） |
| P6 定向 | `pytest -q tests/test_admin_ops.py` → 5 passed（概览/审计/评测运行、批量成功+部分失败+幂等+冲突、限流上限、重建） |
| 纯逻辑 | `pytest -q tests_unit` → 10 passed |
| 前端 | `pnpm test` → 56 passed；`type-check` 通过；`vite build` ✓ 1.85s（Monaco 体积告警仍在）；`gen:api` 已更新 `schema.d.ts` |
| 备份 | `backup.sh`：`db.dump` 81,147 B、`testdata.tar.gz` 448 B、manifest SHA256/alembic `0005_ops`/git `ac77937`，耗时 1s |
| 恢复 | `restore.sh` 恢复到新库 `oj_restored` + 新数据目录：校验 SHA256、`pg_restore`、解包、storage_key 核对通过，耗时 1s（墙钟 2.7s） |
| 恢复后读 | API 读取题目/比赛/提交详情/源码/榜单全部 200，提交 AC、solved=1，0.34s；`rebuild-rankings` 与 `rebuild-contest-standings 1` 各 1.9s |
| 恢复后重判 | 对恢复库提交发起批量重判 → generation 2，成功 1、失败 0 |
| 清理 | `cleanup --dry-run` 1/1/1 → 实跑 1/1/1 → 再次 0/0/0；`gc-test-data --dry-run` 可执行 |

### 环境与已知限制

- 本机 WSL 仍被安全策略拦截；为完成 A7 实演，使用独立 PostgreSQL 17.6 + Redis 7.4 目标版本栈（**不是**已关闭的 PostgreSQL 16/Redis 5 回退栈），仅用于本轮验证，不进入仓库。
- go-judge 端口 5050 未启动，`judge_real` 用例按标记跳过（27 项跳过含该类）；批量重判的队列/评测执行以测试替身覆盖，真实判题链路沿用 P5/A6R 证据。
- 批量重判为同步完成、单批上限默认 50；`GET /admin/rejudge-batches/{id}` 提供结果与进度查询。若后续需要更大批量，改为后台作业并复用批次表。
- 备份恢复实测数据集很小（2 用户/1 题/1 测试集/1 比赛/1 提交），RTO 数秒仅为流程验证；正式环境按数据体积估算。RPO 由备份频率决定（建议每日 + 变更前）。
- 前端 `/admin/ops` 完成类型检查与构建，未做浏览器手工走查；P7 联调时补。

### 下一步

P6 交付等待独立复核；通过后进入 P7 联调、压测与交付（A8）。

## P6 独立复核与补修入口（2026-11-21）

复核基线为 `de25635`，父提交 `ac77937`。在目标隔离 PostgreSQL／Redis 栈复跑后端全量及单测，294 通过、27 跳过。前端 56 通过，Ruff、格式检查、mypy、前端类型检查和构建均通过。

用真实脚本和替身数据库命令确认，只有目录而无测试点的归档可通过恢复，无法解包时脚本已写完数据库，连接失败会在 stderr 打印带虚构密码的 URL。用真实隔离数据库和 Redis 确认，限额耗尽后的同键同内容重放返回 429，合法与越界编号混合时报 500。上次的正常恢复记录保留在 A7。

修订步骤、回归预期与完整 Prompt 见 [P6_REMEDIATION_PLAN.md](P6_REMEDIATION_PLAN.md)。当前验收项为 A7R 和 A4 的批量重判条目。

## P6-R 补修交付（2026-11-21）

基线 `de25635`（父提交 `ac77937`）。按 [P6_REMEDIATION_PLAN.md](P6_REMEDIATION_PLAN.md) 第 8 节完成 R1–R5，验收依据为 A7R 与 A4 批量重判条目。

### 已完成改动

| 编号 | 交付 | 位置 |
| --- | --- | --- |
| R1 | 同一快照 + 逐测试点校验 + 原子发布：`storage_write_lock` → `REPEATABLE READ READ ONLY` 导出快照 → `pg_dump --snapshot` → 同事务查询计数/迁移版本/测试点 → 逐文件核对存在性、字节数、SHA256（允许零字节）→ 归档回读校验 → 一次改名发布；失败留在 `.incomplete-*` 并写 `FAILED.json`，保留清理只删带清单的完成目录；并发备份用 advisory try-lock 串行化 | `backend/app/backup/{pg,manifest,archive,create}.py`、`deploy/backup/backup.sh` |
| R2 | 恢复顺序与重试：清单校验 → 隔离解包（拒绝绝对路径/`..`/链接/重复成员）→ 一次性暂存库按转储事实逐文件核对 → 空目标预检 → `pg_restore --single-transaction` → 同卷原子发布 → 复核；阶段状态写入 `<dir>.restore-state.json`，`database_restored` 后失败可对同一目标续跑；`--force` 覆盖非空库/目录并保留旧目录；v1 清单仍可恢复 | `backend/app/backup/restore.py`、`deploy/backup/restore.sh` |
| R3 | 凭据脱敏：连接参数走 `-h/-p/-U/-d`，密码只经 `PGPASSWORD`；子进程 stdout/stderr 经 `Redactor` 替换密码（含 URL 编码）与完整连接串；清单改为 `{host, port, database}`，无用户名/密码/URL | `backend/app/backup/pg.py`、`manifest.py` |
| R4 | 批量重判顺序：结构校验 → 幂等查询（同哈希 200、异哈希 409）→ 事务锁复查 → 运行时上限 → 分钟限流；重放不消耗配额，只有新批次计费并在提交后失效缓存 | `backend/app/services/ops.py` |
| R5 | 编号范围：每个 `submission_ids` 元素在业务查询、批次写入与限流计数前校验 `1..9223372036854775807`；越界/0/负值/非整数 422，混排整批拒绝且无写入 | `backend/app/services/ops.py` |
| 入口 | `python -m app.backup create\|restore`；脚本只负责解释器与环境变量（默认 `uv run --frozen --quiet python`） | `backend/app/backup/__main__.py` |
| 回归 | 脚本级 14 项（快照一致、GC 互斥、并发同戳、缺文件/不可解包/哈希不符、续跑、`--force`、跨备份状态、目标库缺失、v1 兼容、脱敏、恢复后重建与重判）；API 3 项（重放先于限流、并发同键、bigint 边界）；纯逻辑 10 项 | `backend/tests/test_p6r_backup.py`、`backend/tests/test_admin_ops.py`、`backend/tests_unit/test_backup_manifest.py` |
| 文档 | OPERATIONS §7 重写（快照/锁/格式/阶段/重试/脱敏/RPO-RTO）、API_CONTRACT §1.7/§10.6、A7R 与 A4 回填 | `docs/OPERATIONS.md`、`docs/API_CONTRACT.md`、`docs/ACCEPTANCE_CHECKLIST.md` |

### 实际验证

环境：本机独立 PostgreSQL 17.6 + Redis 7.4（`127.0.0.1:15432/16379`），测试库 `oj_test`；PostgreSQL 客户端通过 `OJ_PG_BIN` 注入。WSL/Docker 仍被安全策略拦截，未使用 `compose.test.yml`；已关闭的 PostgreSQL 16/Redis 5 回退栈保持关闭。

| 检查 | 命令与结果 |
| --- | --- |
| 后端静态 | `ruff check .` → All checks passed；`ruff format --check .` → 107 files；`mypy app` → Success，74 source files |
| 后端全量 + 单测 | `pytest -q tests tests_unit --basetemp=<独立目录>` → **321 passed、27 skipped，396.07 s** |
| P6-R 定向 | `pytest -q tests/test_p6r_backup.py tests/test_admin_ops.py` → **22 passed，139.75 s**（14 + 8） |
| 纯逻辑 | `pytest -q tests_unit` → **20 passed，1.32 s** |
| 前端 | `pnpm test` → 56 passed；`type-check` 通过；`vite build` ✓ 1.98 s（Monaco 体积告警仍在）；本轮无前端改动 |
| 脚本默认解释器 | 不设 `PYTHON_BIN` 时 `backup.sh` 经 `uv run --frozen --quiet python` 正常完成（0.81 s） |

### 恢复演练（2026-11-21）

数据集：3 用户、2 题、2 测试集（4 测试点，含 1 个零字节答案）、1 场比赛、3 条提交；源库 2 个内容目录、9 KB 测试数据。

| 步骤 | 结果 | 耗时 |
| --- | --- | --- |
| 备份 | `db.dump` 81,973 B、`testdata.tar.gz` 803 B；清单计数 3/2/3/1/2/4，8 条逐文件校验通过 | 0.65 s（墙钟 1.98 s） |
| 恢复 | 新库 + 新目录：清单/解包/暂存库核对/单事务恢复/发布/复核全部通过 | 3.29 s（墙钟 4.68 s） |
| 榜单与重判 | 练习榜 2、比赛榜 2，entries 与源库逐字段一致；3 条源码一致；历史提交 generation 2 且版本一致 | 0.24 s（墙钟 1.60 s） |
| 坏备份 | 缺测试点文件的归档：exit 1，`stage=verify`，目标库 0 表、无目标目录 | 3.22 s |
| 安全重试 | 同一空目标换正常备份：exit 0，全部计数与文件核对通过 | 2.25 s（墙钟 3.59 s） |

详细阶段、`--force` 语义与 RPO/RTO 说明见 `docs/OPERATIONS.md` §7.2–7.4。

### 已知限制与待验项

- 目标栈为本机独立实例，未在 Linux/CI 目标机复跑；WSL 被安全策略拦截，`deploy/compose.test.yml` 未参与本轮验证。
- 恢复后的“同版本重判”只创建 `QUEUED` run 并核对版本，不执行真实沙箱；真实 go-judge 判题沿用 P5/A6R 证据（go-judge 端口 5050 未启动，27 项真实沙箱用例按标记跳过）。
- `verify` 阶段需要目标角色具备 `CREATEDB`（一次性校验库）；未提供跳过开关，避免降低校验强度。
- 备份耗时随数据库与测试数据体积增长；本次数据集很小，RTO 秒级仅证明流程，正式环境需按体积估算（`verify` 额外一次数据库恢复）。
- `tests/test_p6r_backup.py` 依赖 PostgreSQL 客户端与 `STORAGE_LOCK_NAMESPACE` 一致；缺失 `pg_dump` 时按 skip 处理。
- 前端 `/admin/ops` 本轮无改动，浏览器走查仍留到 P7。

### 下一步

第一轮交付后进入独立复核，结果见下方记录。

## P6-R 独立复核与收尾入口

复核版本为 `06589c9`。在 WSL2 Docker 隔离 PostgreSQL 17、Redis 7 环境运行备份恢复与批量重判定向回归 22 项，另用 3 项临时探针复现缺陷。后端纯逻辑 20 项、前端 Vitest 56 项通过，后端 Ruff、格式检查、mypy、前端类型检查和备份脚本 `bash -n` 通过。本次独立复核没有重跑后端全量或真实沙箱。

- 两份备份交叉中断时，`persist` 把前一次的阶段写入新备份状态。普通续跑误报成功，目标库保留旧备份昵称。
- 数据库提交后写状态失败，续跑按非空目标拒绝。目录发布后的对应断点一并纳入回归。
- 过期无关目录被保留策略选中，复核探针拦截了删除调用。

已登记 A7R.7 五个待验项，并提供 [可转发执行 Prompt](P6_REMEDIATION_FOLLOWUP.md#6-完整执行-prompt)。收尾通过独立复核后进入 P7（A8）。

## P6-R 收尾补修（2026-11-21）

基线 `06589c9`（父提交 `de25635`）。按 [P6_REMEDIATION_FOLLOWUP.md](P6_REMEDIATION_FOLLOWUP.md) 完成 R6–R8，验收依据为 A7R.7；A7R.1–A7R.6 与 A4 的既有证据保留。

### 修订前复现（`06589c9` 工作树，隔离 PostgreSQL 17.6 + 真实备份）

| 编号 | 复现输入 | 修订前结果 |
| --- | --- | --- |
| R6 | A 恢复后以 `publish` 故障停在 `database_restored`；B（同计数/同测试文件、昵称不同）以 `--force` + `database` 故障在写库前失败 | 状态文件把 `database_restored` 连同 B 的 `backup_id` 写入（状态串用）；B 普通重试 exit 0 并发布 B 的文件，但目标库昵称仍是 A 的 `p6r_alice` |
| R7 | 恢复完成（数据库已提交）后把状态阶段改写为 `verified`，模拟 `database_restored` 未落盘 | 同一备份普通重试 exit 1：`目标库非空（22 张表）` |
| R8 | 过期、以数字开头、只有无关 `manifest.json` 的目录 | `prune_backups` 返回 `removed=1` 并删除该目录 |

### 已完成改动

| 编号 | 交付 | 位置 |
| --- | --- | --- |
| R6 | 状态 `state_version: 2` 绑定备份身份（两个已验产物 SHA256）、目标身份（`host:port/database` + 解析后目录）与随机尝试 UUID；只有三者匹配才继承阶段；`--force` 总是新尝试；首次状态写入放在预检之后、写库之前，并回读核对 | `backend/app/backup/restore.py` |
| R7 | 数据库恢复改为 `pg_restore` 生成 SQL + `psql -1` 单事务执行，末尾写入 `public.oj_restore_marker`（与恢复同一提交）；发布前在暂存目录写 `.oj-restore-attempt` 并随原子改名进入目标；重试按标记核实同一尝试，跳过已完成的写库或发布；新增 `after_database_commit` / `after_publish` 故障点（仅测试环境） | `backend/app/backup/restore.py`、`backend/app/backup/pg.py` |
| R8 | `prune_backups` 只清理「时间戳目录名 + 真实子目录 + v2 清单 + `tool.name=app.backup` + 目标标识 + 两个产物为普通文件且字节数一致」的到期备份；排除符号链接/目录联接、`keep`、`.incomplete-*`、v1/自定义、坏清单与缺产物；非正保留期不清理 | `backend/app/backup/create.py` |
| 回归 | 新增 6 项脚本级（A/B 身份隔离、DB 提交后断点、发布后断点、无关非空目标、保留清理、链接清理）与 1 项状态身份纯逻辑；替换 1 项旧语义用例 | `backend/tests/test_p6r_backup.py`、`backend/tests_unit/test_backup_manifest.py` |
| 文档 | OPERATIONS §7.1/§7.2/§7.2.1/§7.4/§7.5 更新状态身份、断点、标记边界、`--force` 与保留策略；A7R.7 回填 | `docs/OPERATIONS.md`、`docs/ACCEPTANCE_CHECKLIST.md` |

### 实际验证

环境：本机独立 PostgreSQL 17.6 + Redis 7.4（`127.0.0.1:15432/16379`），`OJ_PG_BIN` 注入客户端；WSL/Docker 仍被安全策略拦截，未使用 `compose.test.yml`；已关闭的 PostgreSQL 16/Redis 5 回退栈保持关闭。

| 检查 | 命令与结果 |
| --- | --- |
| 后端定向 | `pytest -q tests/test_p6r_backup.py tests/test_admin_ops.py` → **28 passed，196.31 s**（20 + 8） |
| 纯逻辑 | `pytest -q tests_unit` → **21 passed，1.38 s** |
| 后端全量 | `pytest -q tests tests_unit --basetemp=<独立目录>` → **328 passed、27 skipped，435.29 s** |
| 静态 | `ruff check .` → All checks passed；`ruff format --check .` → 107 files；`mypy app` → Success，74 source files；`bash -n` 两个备份脚本通过 |
| 前端 | `pnpm test` → 56 passed；`type-check` 通过（本轮无前端改动） |

### 断点与清理演练

- 数据库提交后断点：`after_database_commit` 故障 → exit 1、状态 `verified`、标记尝试一致、目录未创建；普通重试 `resumed from stage=database_restored`，标记 `restored_at` 未变（未重复写库），业务计数与逐文件哈希通过。
- 发布后断点：`after_publish` 故障 → exit 1、状态 `database_restored`、目录标记一致；普通重试 `resumed from stage=files_published`，目录标记未变、无 `.replaced-*`。
- A/B 身份：B `--force` 写库前失败后状态归 B；普通重试被非空保护拒绝且 A 昵称不变；再次 `--force` 后昵称为 B。
- 保留清理：同一临时根内只删除 1 个过期真实备份；当前（即使过期）、无关数字、坏清单、缺产物、v1、`.incomplete-*` 与目录联接均保留；保留期 0/-1 不清理。
- 新恢复路径耗时：同一演练数据集恢复到新库内部 **2.46 s**（墙钟 3.70 s），`oj_restore_marker` 与 `.oj-restore-attempt` 尝试一致，23 张表（22 业务 + 标记）。

### 已知限制与待验项

- 恢复的 `database` 阶段改为 SQL 文本 + `psql -1`：暂存目录会生成与数据库文本体积相当的 `restore.sql`，`verify` 另建一次性库；需要预留临时空间（成功后才清理，失败时保留在 `<dir>.oj-restore-*`）。
- 恢复角色需要目标库 `public` 模式的 CREATE 权限（写标记表）；`verify` 仍需 `CREATEDB`。
- 同一目标的并发恢复尚未串行化，操作者需保证同时只有一个恢复进程。
- 未在 Linux/CI 目标机复跑（WSL 被拦截）；真实 go-judge 未启动，恢复后的重判只创建 `QUEUED` run，沿用 P5/A6R 证据。
- `tests/test_p6r_backup.py` 的链接用例在平台不允许建链/目录联接时跳过并给出原因（本机 Windows 目录联接可执行）。

### 下一步

P6-R 收尾等待独立复核；通过后进入 P7 联调、压测与交付（A8）。

## P6-R 最后一轮补修（2026-11-21）

基线 `5b1d6a4`（父提交 `06589c9`）。针对独立复核补充的两项：`--force` 覆盖在数据库提交后中断的续跑，以及保留清理遇到坏清单时的健壮性。A7R.1–A7R.7 既有证据保留。

### 修订前复现（`5b1d6a4`，隔离 PostgreSQL 17.6 + 真实备份）

| 场景 | 复现输入 | 修订前结果 |
| --- | --- | --- |
| 覆盖续跑 | A 恢复完成后，B 以 `--force` 在 `after_database_commit` 中断（数据库已是 B、目录仍是 A） | 状态停在 `verified` 且无目录授权；普通重试 exit 1 `目标测试数据目录非空`；再带 `--force` 启动新尝试并重写数据库（标记 `attempt_id` 与 `restored_at` 均变化） |
| 坏清单清理 | 过期目录分别使用缺 SHA256、非法 SHA256、非 UTF-8 清单 | 前两者被 `prune_backups` 删除；非 UTF-8 触发 `UnicodeDecodeError`，真实备份入口在发布新备份后异常退出 |

### 已完成改动

| 交付 | 位置 |
| --- | --- |
| 覆盖授权：`--force` 尝试把被覆盖目录的身份写入状态 `overwrite_dir`（优先目录内尝试标记，否则顶层条目形态摘要）；数据库提交后中断的普通重试，凭同一尝试的标记与目录身份继续发布，`_publish_dir` 以保留旧目录的方式改名；目录被换成无关目录时指纹不一致仍拒绝 | `backend/app/backup/restore.py` |
| 坏清单：`load_manifest` 把 `UnicodeDecodeError` 归为解析失败（`ValueError` 分支）；清重复用 `load_manifest` 的结构校验（格式版本、产物条目、SHA256、字节数），缺/非法 SHA256 与非 UTF-8 目录跳过，保留目录归属、普通文件、产物大小与保留期检查 | `backend/app/backup/manifest.py`、`backend/app/backup/create.py` |
| 回归 | `backend/tests/test_p6r_backup.py`（覆盖续跑、目录变化拒绝、真实入口坏清单清理）、`backend/tests_unit/test_backup_manifest.py`（非 UTF-8 解析、目录身份稳定性） |
| 文档 | OPERATIONS §7.1/§7.2.1 补充覆盖授权与坏清单策略；A7R.7 增补两条证据 | `docs/OPERATIONS.md`、`docs/ACCEPTANCE_CHECKLIST.md` |

### 实际验证

环境：本机独立 PostgreSQL 17.6 + Redis 7.4（`127.0.0.1:15432/16379`），`OJ_PG_BIN` 注入客户端；WSL/Docker 仍被安全拦截，未使用 `compose.test.yml`；演练栈随后已停止，旧的 PostgreSQL 16/Redis 5 回退栈保持关闭。

| 检查 | 命令与结果 |
| --- | --- |
| 后端定向 | `pytest -q tests/test_p6r_backup.py tests/test_admin_ops.py` → **31 passed，283.92 s**（23 + 8） |
| 纯逻辑 | `pytest -q tests_unit` → **23 passed，1.49 s** |
| 后端全量 | `pytest -q tests tests_unit` → **333 passed、27 skipped，531.97 s** |
| 静态 | `ruff check .` → All checks passed；`ruff format --check .` → 107 files；`mypy app` → Success，74 source files；`bash -n` 两个备份脚本通过 |
| 前端 | `pnpm test` → 56 passed；`type-check` 通过（本轮无前端改动） |

补充实测：

- 覆盖续跑：普通重试 exit 0 且输出 `resumed from stage=database_restored`；数据库标记 `attempt_id` 与 `restored_at` 保持不变，昵称为 B，旧目录以 A 的标记保留为 `.replaced-*`，逐文件哈希通过；目录换成无关目录后重试仍 exit 1。
- 坏清单：真实 `backup.sh` 在含三类坏清单的根目录中 exit 0，输出 `pruned 1 expired backup(s)`，只删除过期完整备份，新备份正常发布。

### 已知限制与待验项

- 与上一轮相同：恢复需要 `CREATEDB`（校验库）与目标库 `public` CREATE（标记表）；SQL 文本恢复需预留约一份数据库文本的暂存空间；同一目标的并发恢复未串行化。
- 该轮覆盖授权以目录内尝试标记或顶层条目摘要为凭据，不校验目录内容哈希；已由下一轮（`259c6b5` 之后）的文件系统对象身份取代。
- 未在 Linux/CI 目标机复跑；真实 go-judge 未启动，恢复后的重判只创建 `QUEUED` run，沿用 P5/A6R 证据。

### 下一步

P6-R 最后一轮补修等待独立复核；通过后进入 P7 联调、压测与交付（A8）。

## P6-R 边界补修（2026-11-21）

基线 `259c6b5`（父提交 `5b1d6a4`）。补齐覆盖授权的对象身份与清单 SHA256 严格性，验收依据为 A7R.7；A7R.1–A7R.6 与 A4 既有证据保留。

### 修订前复现（`259c6b5` 工作树，隔离 PostgreSQL 17.6 + 真实备份）

| 场景 | 复现输入 | 修订前结果 |
| --- | --- | --- |
| 覆盖对象身份 | 无本工具标记的目录先 `--force` 恢复 B，并在 `after_database_commit` 中断；把原目录整体移走，放入无标记复制件（顶层文件同名同大小，`alpha.bin` 内容不同） | 状态 `overwrite_dir` 为顶层摘要 `tree:3bfc04eb…`；复制件的旧版摘要与原目录完全相同，普通重试 **exit 0** 并把冒充目录改名为 `.replaced-82f54a9d`；数据库标记未重写 |
| SHA256 严格性 | 过期备份的两个产物 `sha256` 改为 64 位合法十六进制 + 尾随换行 | `prune_backups` 仍视为有效归属，返回 `removed=1` 并删除该目录（`re.match` 的 `$` 接受结尾换行） |

### 已完成改动

| 交付 | 位置 |
| --- | --- |
| 覆盖授权绑定目录对象：`_dir_object_identity` 取 `st_dev` + `st_ino`（Windows 为卷序列号与文件索引），状态 `overwrite_dir = {kind: "fs-object", device, inode}`；只有本版本结构且与当前目录一致才授权。`_publish_dir` 在改名瞬间再次核对身份。首次 `--force` 无法取得稳定身份时直接拒绝登记。旧版 `tree:`/`attempt:` 字符串、结构不符、读取失败或 `st_dev`/`st_ino` 为 0 一律不授权 | `backend/app/backup/restore.py` |
| SHA256 严格校验：`_sha256_value` 要求字段为字符串且 `fullmatch` 完整匹配 64 位小写十六进制；`load_manifest` 与 `verify_product_file` 共用。尾随换行、大写、长度不符与非字符串均判为无效 | `backend/app/backup/manifest.py` |
| 回归：新增冒充目录拒绝、真实入口尾随换行清单保留两项脚本级用例；单测新增 SHA256 严格性参数化（10 组）与目录对象身份用例 | `backend/tests/test_p6r_backup.py`、`backend/tests_unit/test_backup_manifest.py` |
| 文档 | OPERATIONS §7.1/§7.2.1/§7.4/§7.5 更新身份授权与 SHA256 规则；A7R.7 增补边界证据 | `docs/OPERATIONS.md`、`docs/ACCEPTANCE_CHECKLIST.md`、`docs/IMPLEMENTATION_STATUS.md` |

### 实际验证

环境：本机独立 PostgreSQL 17.6 + Redis 7.4（`127.0.0.1:15432/16379`），`OJ_PG_BIN` 注入客户端；WSL/Docker 仍被安全策略拦截，未使用 `compose.test.yml`；演练栈随后已停止，旧的 PostgreSQL 16/Redis 5 回退栈保持关闭。

| 检查 | 命令与结果 |
| --- | --- |
| 后端定向 | `pytest -q tests/test_p6r_backup.py tests/test_admin_ops.py` → **33 passed，265.98 s**（25 + 8） |
| 纯逻辑 | `pytest -q tests_unit` → **33 passed，1.78 s** |
| 后端全量 | `pytest -q tests tests_unit` → **345 passed、27 skipped，526.95 s** |
| 静态 | `ruff check .` → All checks passed；`ruff format --check .` → 107 files；`mypy app` → Success，74 source files；`bash -n` 两个备份脚本通过 |
| 前端 | `pnpm test` → 56 passed；`type-check` 通过（本轮无前端改动） |

关键实测：

- 冒充目录：普通重试 exit 1，`stage=precheck: 目标测试数据目录与原覆盖授权不符`；冒充目录与被移走原目录的逐文件字节/SHA256 全部未变，无 `.replaced-*`，数据库标记与昵称仍为 B。
- 正常续跑：原目录未被替换时普通重试 exit 0，输出 `resumed from stage=database_restored`；数据库标记 `attempt_id` 与 `restored_at` 不变，昵称为 B，旧目录以 `.replaced-*` 保留。
- 尾随换行：真实 `backup.sh` 在含正常过期备份与尾随换行清单目录的根上 exit 0，输出 `pruned 1 expired backup(s)`；只删除正常过期备份，尾随换行目录保留，新备份发布成功。
- 单元：`test_manifest_sha256_requires_strict_lowercase_hex` 10 组参数全部通过；`test_dir_object_identity_is_bound_to_the_directory_object` 验证复制件身份不同、字符串摘要不授权、符号链接/缺失路径返回 `None`。

### 已知限制与待验项

- 覆盖身份依赖文件系统提供稳定 `st_dev`/`st_ino`；网络盘或特殊文件系统返回 0 时首次 `--force` 拒绝登记，需要先手工移走目标目录。
- 身份只证明「同一个目录对象」，不校验目录内容；在同一目录对象内就地改写内容（未替换目录）不在防护范围。
- 恢复仍需 `CREATEDB`（校验库）与目标库 `public` CREATE（标记表）；SQL 文本恢复需预留约一份数据库文本的暂存空间；同一目标并发恢复未串行化。
- 未在 Linux/CI 目标机复跑；真实 go-judge 未启动，恢复后的重判只创建 `QUEUED` run，沿用 P5/A6R 证据。

### 下一步

交付后的独立复核见下方记录。

## P6-R 独立复核通过（2026-11-21）

复核代码版本 `b88e50e`。后端运行于 Windows，使用独立 WSL2 Compose 的 PostgreSQL 17.11、Redis 7.4.12，备份客户端由 `OJ_PG_BIN` 指定。定向测试使用短临时根，复核后停止隔离栈。

- `uv run --frozen python -u -m pytest -q tests/test_p6r_backup.py tests/test_admin_ops.py` → **33 passed，132.76 s**。原目录正常续跑时数据库标记保持不变；无标记同形目录替换被拒绝；尾随换行的 SHA256 清单保留，正常到期备份仍清理。
- 另用临时目录在发布前模拟替换，`_publish_dir` 拒绝改名，原目录、替换目录与待发布文件均保留。
- `uv run --frozen python -m pytest -q tests_unit` → **33 passed**。Ruff、格式检查、mypy 和两个备份脚本的 `bash -n` 均通过；前端 `pnpm test` **56 passed**，`pnpm type-check` 通过。

后端全量沿用交付记录（345 passed、27 skipped）。Linux 目标端的恢复与真实 go-judge 回归按 P7/A8 的目标环境验证。进入 [P7 联调、压测与交付](AI_EXECUTION_PROMPTS.md#9-p7-联调压测与交付-prompt)。

## P7 联调、压测与交付（2026-11-21）

基线 `b88e50e`。完整证据见 [DELIVERY_REPORT.md](DELIVERY_REPORT.md)，验收回填见 [ACCEPTANCE_CHECKLIST.md](ACCEPTANCE_CHECKLIST.md) A8。

### 本轮交付

| 交付 | 位置 |
| --- | --- |
| 启动与部署说明：开发依赖、迁移、管理员、同源预览、生产 Compose、测试命令、Windows 注意事项 | `README.md` |
| 生产编排：PostgreSQL/Redis/API/Dispatcher/Worker/go-judge/Nginx，健康检查、卷与内部判题网络 | `deploy/compose.prod.yml` |
| 生产镜像：后端（uv 锁文件 + 迁移）与前端（Vite 构建 + Nginx） | `deploy/Dockerfile.backend`、`deploy/Dockerfile.frontend` |
| 生产配置样例（密码、判题令牌、Origin、Cookie Secure、连接池） | `deploy/.env.prod.example` |
| 本机生产构建同源预览（`/api` 代理） | `frontend/vite.config.ts` |
| 连接池可配置（P7 压测发现默认 5+10 在 100 并发下 30 s 超时） | `backend/app/core/config.py`、`backend/app/core/db.py`、`backend/.env.example` |
| 提交列表批量摘要（消除每行 6 次查询的 N+1） | `backend/app/services/submission_service.py`、`backend/app/api/submissions.py`、`backend/app/api/contests.py` |
| P7 交付报告（环境、数据规模、p50/p95/p99、受理、恢复、权限、阻断项） | `docs/DELIVERY_REPORT.md` |

### 实际验证

环境：Windows 10（Ryzen 9 7940H，8C/16T，15.2 GiB）；本机独立 PostgreSQL 17.6（联调 5432 / 测试 15432）与 Redis 7.4（16379）；WSL2/Docker 被安全策略拦截，go-judge 与 Nginx 未运行。

| 检查 | 结果 |
| --- | --- |
| 空库迁移与启动 | `oj_p7` 5 个迁移 → `seed-demo` → 创建管理员/用户；`live` 200、`ready` 200 |
| 后端全量 | `pytest -q tests tests_unit` → **345 passed、27 skipped，596.81 s**（skip 为真实沙箱） |
| 静态/锁 | Ruff 全绿、格式 107 文件、mypy 74 源文件、`uv lock --check` 通过、`bash -n` 通过 |
| 前端 | `pnpm install --frozen-lockfile`、`pnpm test` 56 passed、`pnpm type-check`、`pnpm build`（6.0 MiB） |
| 浏览器 E2E | 用户登录/报名/比赛提交/详情/榜单；管理员重判（accepted，generation 3）/建题/上传/发布/公开可见 |
| 读取压测 | 50 并发 5,911 req/30 s，p95 377.6 ms；100 并发 5,859 req/30 s，p95 929.6 ms；全部 200 |
| 提交受理 | 20 次/秒 × 30 s：600/600 返回 202，p95 21.2 ms，0 个 5xx |
| 队列恢复 | 停止 Worker 后 3 条 QUEUED，清空 broker 后重启，24.77 s 全部 `FINISHED`（无沙箱均 `SE`） |
| 榜单缓存 | 冷读 38.7 ms、热读 3.3 ms；重建 99 条 1.71 s；比赛榜 1.62 s |
| 备份/恢复 | 100 用户 / 1,003 题 / 10,004 提交：备份 1.05 s、906 KB；恢复到新库新目录 3.16 s，计数一致，榜单与业务行抽查通过 |
| 权限边界 | 私有题/他人源码 404、管理接口越权 404、无 CSRF 403、非法 Origin 403、Cookie HttpOnly+SameSite |

### 待验与阻断

- 真实 go-judge：5050 不可达，`OJ_REAL_JUDGE=1` 首个用例报 `JudgeUnavailable`，27 项 skip；需 Linux + cgroup 构建 `fastapi-oj-judge:1.14.0`，记录 digest 与判题吞吐。
- Nginx：本机无 Nginx/Docker，E2E 使用 Vite preview；需目标环境 `nginx -t` 与 `compose.prod.yml` 验证静态回退 404、反代、上传与 Cookie。
- 生产镜像未构建；`compose.prod.yml` 仅通过 YAML 解析与静态审阅。
- 100 并发 p95 929.6 ms 未达 500 ms 目标（单 Windows 进程约 195 req/s）；50 并发达标。建议 Linux 多 worker 后复测。
- 超载突发 429、持续判题期间的排行榜延迟、真实判题吞吐/队列等待未测。
- Vite preview 对未知路径回退 200 index（无数据泄漏），与 Nginx 404 语义不同。

### 下一步

独立复核结果与下一步见下节。

## P7 独立复核与补修入口

复核版本为 `1f43f55`。Windows 隔离 PostgreSQL 17.6、Redis 7.4 环境中，提交、比赛、榜单定向 **69 passed**，后端纯逻辑 **33 passed**，前端 **56 passed**。静态检查、前端类型检查和生产包构建通过。后端全量沿用交付方记录。WSL2 两次报宿主资源不足，原生 Nginx 启动命令被本地执行策略拦截。

独立复核确认四项生产入口缺口。Nginx 少了 11 条 SPA 路由；空库连接就绪时题库 API 仍返回 500；生产代理来源未被信任，登录和注册的 IP 额度落到同一代理；`deploy/.env.prod` 尚无 Git 忽略规则，生产构建未排除本机依赖与环境文件。压测需复核 20 个账号、600 条受理和默认 2 秒间隔的实际配置，目标机 100 并发与真实判题容量待测。

按 [P7-R 执行 Prompt](P7_REMEDIATION_PLAN.md#6-完整执行-prompt) 先补修生产入口，再补 A8.4 目标环境证据。

## P7-R 交付（2026-11-21）

基线 `1f43f55`（父提交 `b88e50e`）。四项生产入口补修完成，A8.4 在 WSL2 Linux Docker 目标栈复验，等待独立验收。完整证据见 [DELIVERY_REPORT.md](DELIVERY_REPORT.md) §11。

### 已完成改动

| 项 | 交付 |
| --- | --- |
| R1 SPA 路由 | `deploy/nginx/oj.conf` 补齐 submissions/rankings/contests/profile/users 前缀；新增 `%2f` 编码穿越拦截；`tests_unit/test_deploy_entrypoints.py` 对照 Vue Router 与 Nginx，检查 API/静态/私有数据边界 |
| R2 迁移门控 | `deploy/compose.prod.yml` 新增 `migrate` 服务（同一后端镜像执行 `alembic upgrade head`），backend 以 `service_completed_successfully` 等待，Dispatcher/Worker/Nginx 再等待 backend healthy；README 更新启动、升级、失败重试、管理员与备份命令 |
| R3 受信代理 | `Settings.forwarded_allow_ips` 与新入口配置；生产只信任固定地址 Nginx `172.28.0.10`，Nginx 以 `$remote_addr` 重建 XFF；开发默认空串继续忽略转发头 |
| R4 凭据与上下文 | `.gitignore` 忽略 `deploy/.env.prod`；新增根 `.dockerignore`；前端镜像只复制构建所需文件并按锁文件安装；后端镜像补充 `postgresql-client`；`packaging==26.3` 修复 `--no-dev` Worker 启动缺失 |
| 测试 | 新增 `tests_unit/test_deploy_entrypoints.py` 5 项；保留既有 P7 规划文档改动 |
| 文档 | README、`.env.prod.example`、A8/A8.4、交付报告与本文件 |

### 目标栈实测

环境：WSL2 Ubuntu 24.04.1，Docker 29.9.3 / Compose 5.7.0，PostgreSQL 17.11，Redis 7.4.12，go-judge v1.14.0（Go 1.27.3）；后端镜像 `fastapi-oj-backend:p7r`（`4e4da4742fa2`），前端 `fastapi-oj-frontend:p7r`（`11aa45b1ca31`），判题 `b74dbb187e25`。

| 检查 | 结果 |
| --- | --- |
| Compose 配置与空卷启动 | `config --quiet` 通过；`up -d --build` 后 migrate 退出 0（5 个迁移），backend healthy，worker/nginx/dispatcher 启动；`/api/v1/problems` 200 |
| 迁移失败与重试 | 故障 DATABASE_URL：migrate Exited(1)，backend/worker/dispatcher/nginx not started；修复后重试全部启动 |
| 旧库升级/重启 | `oj_upgrade` 0004→0005 保留 1 用户/题/提交/QUEUED run/outbox；`down`（保留卷）后 `up -d` 数据保留 |
| Nginx | 生产镜像 `nginx -t` 通过；19 条 SPA 路由 200，未知/缺失/穿越/私有数据 404，静态资源 200 |
| R3 配额 | A 注册第 6 次 429（`Retry-After: 3419`），B 201/200；A 登录第 11 次 429（`Retry-After: 60`），旋转 XFF 无效 |
| 浏览器闭环 | 用户练习 AC（#1）、比赛报名/提交 AC（#2）、榜单；管理员建题/上传/发布/`/admin/ops` 重判 generation 2 AC；Cookie HttpOnly/SameSite=Lax，CSRF 403，越权 404，私有题 404 |
| 真实判题 | `test_judge_real.py` 25 passed（36.49 s）；`test_p5_worker.py` 2 passed（5.53 s）；Worker 强停 76 s AC（attempt 2）；broker 清空 69 s 全部 AC |
| 受理压测 | 120×5 默认限额：600 × 202（29.99 s，20.01/s），三表各 +600，600 QUEUED；恢复 Worker 145 s 全部 AC |
| 读取压测 | 50 并发 p95 540.4 ms；100 并发 p95 1,443.6 ms；持续判题 50 并发 p95 483.8 ms；200 并发过载后 50 并发 p95 675 ms；全部 200 |
| 缓存/恢复 | 榜单冷 20.7 ms / 热 5.2 ms；重建 126 条 1.65 s、比赛榜 1.34 s；超载提交 429 后 2.1 s 恢复 |
| 备份/恢复 | 备份 0.25 s（739 KB）；恢复 0.71 s（127 用户 / 1003 题 / 10627 提交 / 1 比赛）；恢复库榜单重建与历史重判 generation 3 AC |
| 静态/前端 | Ruff、格式（108 文件）、mypy（74 源文件）、`uv lock --check` 通过；前端 56 passed、type-check、build 通过 |

### 已知限制与待验项

- 目标环境为 WSL2 单机 1.9 GiB 内存，非独立物理 Linux；WSL 服务压力下偶发 `WSAETIMEDOUT`，已用保活进程维持。
- 100 并发读取 p95 `1,443.6 ms` 未达 500 ms 建议目标；单 API 进程约 160–173 req/s，未验证多 worker。
- 入口为 HTTP，未实测 HTTPS `Secure` Cookie；外层 TLS 代理链仅文档化。
- 镜像标识为本地构建 ID，非仓库 digest；压测来源为 Compose 私有网络固定地址。
- 后端全量：WSL2 Linux venv `pytest -q tests tests_unit` → **326 passed、51 skipped，81.86 s**；skip 为 27 项真实沙箱（另跑 `OJ_REAL_JUDGE=1` 25 passed、Worker 2 passed）与 24 项需 PostgreSQL 客户端工具的备份脚本用例（备份/恢复已在目标容器实测）。详见交付报告 §11.9/§11.10。

### 下一步

基于 `1f43f55` 的交付提交为 `93f05ce`。独立复核结果见下节。

## P7-R 独立复核与部署收尾（2026-11-22）

在 `93f05ce` 的运行栈核对镜像与 Alembic `0005_ops`，`nginx -t` 与路由抽查通过，数据库中两条既有有效结果均为 AC，真实 go-judge 加法冒烟通过。后端纯逻辑 **38 项**、前端 **56 项**和静态检查通过。容量与完整沙箱套件沿用交付记录，HTTPS 仍待验。

三个已复核的部署问题进入 A8.5。新容器挂相同数据卷时看不到恢复目录；含 `@` 的虚构密码经原始 URL 拼接后解析错误；虚构的 `frontend/.env.production` 可进入构建上下文。编写方案时另用虚构密码核实，编码 URL 在现有 Alembic 配置入口需要处理百分号插值。

执行 [部署收尾 Prompt](P7_REMEDIATION_FOLLOWUP.md#6-完整执行-prompt)，本轮合并跑定向验收。后续开发以功能为批次，发版时集中做完整回归、E2E、压测和故障演练。

## P7-R 部署收尾交付（R5–R7，2026-11-22）

基线 `93f05ce`。使用独立 Compose 项目 `fastapi-oj-close`（子网 `172.31.0.0/24`、Nginx `172.31.0.10`、入口 `18081`、独立 PostgreSQL/Redis/卷），旧项目 `fastapi-oj` 及其数据保持运行。完整命令与结果见 [DELIVERY_REPORT.md](DELIVERY_REPORT.md) §12。

### 已完成改动

| 项 | 交付 |
| --- | --- |
| R5 持久化恢复 | 恢复目标改为测试数据卷子目录 `/data/testdata/restored`；Compose 新增 `TEST_DATA_DIR` 参数；恢复暂存/发布同卷；API 读写、Worker 只读；README 增加恢复、切换、回退命令 |
| R6 连接配置 | `Settings` 支持显式 `DATABASE_URL` 优先，否则由 `POSTGRES_*` 经 SQLAlchemy `URL.create` 编码构造；Compose 传原始密码给 PostgreSQL、组件给应用；Alembic `set_main_option` 做 `%%` 转义；新增 `tests_unit/test_db_url.py` 3 项 |
| R7 构建上下文 | `.dockerignore` 覆盖任意层级 `.env`、`.env.local`、`.env.*`；样例仍由 Git 跟踪；静态测试新增对应断言；生产镜像重建 |
| 部署参数 | Compose 支持 `COMPOSE_SUBNET`、`NGINX_IP`，便于独立项目使用不重叠子网与未占用端口；`FORWARDED_ALLOW_IPS` 同步 |

### 定向验收结果

| 检查 | 结果 |
| --- | --- |
| R5 恢复 | `oj_restored` + `/data/testdata/restored`：0.77 s，users=127、problems=1003、submissions=10627、contests=1、suites=2、cases=3、verified_files=6 |
| R5 哈希 | suite 1 `001.in` 4 B / `f251ddc1…f4f14a`、`001.out` 2 B / `1121cfcc…302a2`；suite 2 `001.in` 4 B / `337b794c…f6e81`，与恢复库一致 |
| R5 容器重建 | backend `14a890…` → `e6417d…`，worker `071d6d…` → `a8a365…`；API 挂载 rw、Worker 挂载 ro |
| R5 历史重判 | 提交 #1：generation 2 → 3（run 10629），`current_run` 与 `effective_run` 均为 AC |
| R6 迁移/API | 含 `@`/`%` 占位密码，隔离空库 0001→0005 成功，migrate exit 0，`health/ready` 200 |
| R6 判题/备份 | Worker 真实判题 AC；备份 0.22 s（suites=1、cases=2、files=4）；显式编码 URL 连接返回 `oj` |
| R7 排除 | 虚构 `frontend/.env.production`、`.env.staging` 构建探针报 `CopyIgnoredFile` 与 `not found` |
| R7 构建 | 上下文后端 616.89 kB、前端 516.64 kB；镜像 backend `0813ec32a68f`、frontend `72d322ace356`、judge `025435e36cfb` |
| 定向回归 | `pytest -q tests_unit tests/test_submissions.py tests/test_auth.py` → **92 passed，14.98 s** |
| 后端全量 | `pytest -q tests tests_unit` → **329 passed、51 skipped，85.53 s**（skip：27 真实沙箱 + 24 需 PostgreSQL 客户端的备份脚本用例） |
| 静态/前端 | Ruff、格式 109 文件、mypy 74 源文件、`uv lock --check` 通过；前端 56 passed、type-check 通过，生产构建已在 R7 完成 |

### 剩余限制与下一步

- 本轮未重复完整 E2E、全量压测和故障演练，按发版计划在候选提交集中执行；既有 Nginx 路由矩阵、真实沙箱与容量报告继续作为 `93f05ce` 证据。
- R5 验收栈与旧栈共用 WSL2 单机；恢复切换需显式修改 `POSTGRES_DB` 与 `TEST_DATA_DIR`，回退使用同一 `up -d --force-recreate`。
- 显式 `DATABASE_URL` 中的保留字符仍需人工 percent-encode；HTTPS 与 100 并发容量未在本轮复测。
- 交付提交为 `03d7c14`。独立复核见下方记录。

## P7-R 部署收尾独立验收（2026-11-22）

验收 `03d7c14`，保留旧栈与隔离栈。两个 Nginx 入口的 API 就绪检查均为 200。独立核对 API 和 Worker 使用恢复库，分别核验恢复卷中的 6 个测试文件及哈希。额外创建的只读容器也能读到恢复目录。恢复库提交 #1 的当前与有效结果均为 generation 3、AC。

两个进程使用含 `@`、`%` 的测试凭据连接成功。用虚构 `frontend/.env.production` 实测 Docker 构建上下文排除生效。后端纯逻辑 **41 passed**，Ruff、格式、mypy 通过。重建后的真实重判、完整后端套件与生产镜像构建沿用交付方记录。

README 补充显式 `DATABASE_URL` 场景的恢复库切换与回退说明。后续按功能批次推进，完整 E2E、压力与故障演练集中在发版候选版本执行。

## Windows 原生判题适配（2026-11-22）

基线 `03d7c14`。新增 `backend/app/judge/execution.py`，把编译/运行命令、工作路径、环境变量、产物名、输出收集与平台输出限制集中为 Linux/Windows 两套 `ExecutionProfile`；`OJ_JUDGE_PLATFORM` 显式覆盖，否则 Windows 选 Windows、其他选 Linux。`runner.py` 按 `output_mode` 分派：Linux 保留 `/w` + shell `ulimit` + `copyOutCached`，Windows 使用相对文件名、`main.exe` 与 `files` 收集。未知语言回退数据库 `language_profiles`。

| 检查 | 结果 |
| --- | --- |
| Windows Python | API 202 → outbox → Dispatcher → Celery → 独立 Worker → Windows go-judge：**AC**、attempt 1、31 ms、17,006,592 B |
| Windows C++17 | MinGW `g++.exe` 15.2.0 编译 `main.exe` 并运行：**AC**、attempt 1、16 ms、9,318,400 B |
| Windows CE | `py_compile` 失败，**CE**，`SyntaxError: '(' was never closed` 日志落库 |
| Windows TLE | 1000 ms CPU 上限生效，**TLE**，实测 1,031 ms |
| Windows 输出 | `files` 收集 stdout/stderr；`files.max` 超限探针返回 **OLE**，空 stdout 返回空字符串 |
| Windows 集成 | `pytest tests/test_judge_windows.py -q -s` → **1 passed，8.58 s** |
| Linux 冒烟 | 现有 `fastapi-oj-judge:1.14.0`：C++ AC 编译一次/两点复用/缓存清理 **1 passed，2.43 s**；Python AC **1 passed，1.79 s** |
| 定向回归 | 判题/Worker `test_judge_units.py`、`test_judge_budget.py`、`test_p5_worker.py` → **37 passed、1 skipped** |
| 单元/静态 | `tests_unit` 45 passed；Ruff、`ruff format --check`、mypy 通过 |

启动与平台差异见 [README](../README.md) 的“判题执行模式”一节，完整实测见 [DELIVERY_REPORT.md](DELIVERY_REPORT.md) §13。Windows 无 cgroup/ulimit，隔离强度弱于 Linux，只用于开发/本机验收；本批未覆盖完整 E2E、压测、故障演练及 Windows MLE/RE 的 Worker 集成用例。回退方式为撤销本批次提交，无数据库迁移或部署配置变更。

## Windows 判题独立复核与补修入口

复核 `6f63166`，后端纯逻辑 **45 passed**，Ruff、格式检查与 mypy 通过。复现三处兼容问题。其一，Windows Worker 连接 WSL2 判题时默认为 Windows，`.env` 中的平台配置未生效。其二，Linux 的 C++17 与 Python 请求按语言名覆盖了提交绑定的语言命令。其三，用现有 Linux go-judge 的相同 REST 收集接口确认，JSON 字符串回传改变非 UTF-8 输出，而缓存文件下载保留原始字节。Windows 原生启动被本地执行策略拦截，真实 Windows 字节链路待验。

按 [兼容补修 Prompt](WINDOWS_JUDGE_REMEDIATION_PLAN.md#6-完整执行-prompt) 一次修齐三项并跑定向验收。完整 E2E、压测与故障演练留到发版候选提交集中执行。

## Windows 判题兼容补修完成（2026-11-22）

在 `6f63166` 上完成三项修复，交付提交见本轮 git 记录。

| 检查 | 结果 |
| --- | --- |
| 平台配置 | `Settings` 读取 `OJ_JUDGE_PLATFORM`（默认 `linux`）、`OJ_WINDOWS_GPP`、`OJ_WINDOWS_PYTHON`；`.env` 与进程环境均生效，进程优先。默认平台 + Windows Worker → 真实 Linux 沙箱 **AC，5.25 s**；临时 `.env` 驱动 Windows 原始字节测试 **1 passed，8.21 s** |
| Linux 语言版本 | Linux 直接使用提交绑定的 `language_profile_id`，不再按 `language_key` 覆盖；同键两份不同命令的单测核对源码名、编译、产物与运行落位；真实 Linux 冒烟 **2 passed，2.61 s** |
| Windows 原始字节 | `cmd /d /s /c` 重定向 + `copyOutCached` + `/file/{id}`；`ff` AC、`fe` WA、1024 字节恰好等于上限 AC、1025 字节 OLE、空输出 AC；真实 Windows Worker **2 passed，15.22 s**，缓存清空 |
| 回归 | `tests_unit` **48 passed**；判题/Worker 定向 **37 passed、1 skipped**；Ruff、`ruff format --check`、mypy 通过 |

Windows 无 cgroup/ulimit，`copyOutMax` 不阻止进程继续写盘，隔离强度弱于 Linux；本批未覆盖完整 E2E、压测、故障演练及 Windows MLE/RE Worker 集成。回退方式为撤销本轮提交，无数据库迁移或部署拓扑变更。

## Windows 执行边界独立复核（2026-11-22）

复核 `0d1853c`，`tests_unit` 48 passed，判题/Worker 定向 37 passed、1 skipped，Ruff、格式检查和 mypy 通过。Windows shell 探针复现含空格的路径被拆开，Worker 替身复现 stderr 下载失败中断 stdout 比较。按 [补修方案](WINDOWS_JUDGE_FOLLOWUP.md) 一次处理两项。

## Windows 执行边界补修完成（2026-11-22）

| 检查 | 结果 |
| --- | --- |
| 含空格解释器 | `cmd /S` 剥掉路径引号导致拆行；改为 `cmd /d /c`。真实 `C:\Temp\oj judge space\vpy\Scripts\python.exe` 经 Worker **FINISHED/AC**，31 ms、attempt 1 |
| Windows 全量定向 | `tests/test_judge_windows.py` **3 passed，20.34 s**；Python/C++、CE/TLE、非 UTF-8 exact、空输出、OLE 与缓存清理通过 |
| stderr 缓存 | 运行阶段只下载 stdout；替身测试断言 AC、下载列表仅 `out-1`、删除 `err-1`/`input-1`/`out-1` |
| 回归/静态 | `tests_unit` **49 passed**；判题/Worker **37 passed、1 skipped**；真实 Linux AC **1 passed，2.06 s**；Ruff、格式、mypy 通过 |

启动方式不变，`OJ_WINDOWS_PYTHON` 可直接使用含空格路径。Windows 仍无 cgroup/ulimit，只用于开发/本机验收；完整 E2E、压测、故障演练留到发版候选。回退方式为撤销本轮提交，无数据库迁移或部署拓扑变更。

**独立复核（`db1b216`）**。原生 Windows go-judge v1.14.0 临时监听回环端口，`uv run --frozen python -m pytest -q -s tests/test_judge_windows.py` **3 passed，20.35 s**，含空格路径用例以 `sys.executable` 精确匹配得到 AC。`uv run --frozen python -m pytest -q tests_unit` **49 passed**，其中 Windows stderr 用例确认只下载 stdout，并尝试删除本次输入和两个输出缓存。`tests/test_judge_units.py`、`tests/test_judge_budget.py`、`tests/test_p5_worker.py` **37 passed、1 skipped，4.66 s**，跳过项需 Linux go-judge 和 `OJ_REAL_JUDGE=1`。Ruff、格式检查和 mypy 通过。临时 Windows 判题进程已停止。

## A10 账号管理与密码恢复完成（2026-11-22）

在 `db1b216` 上补齐浏览器入口，后端账号接口、令牌消费与会话撤销逻辑未改。

| 检查 | 结果 |
| --- | --- |
| 管理入口 | 新增 `/admin/users`、管理员导航与守卫；搜索/分页/状态/角色/时间、禁用/启用、一次性凭据弹窗与迟到响应清理 |
| 用户入口 | 登录页入口与公开 `/reset-password`；CSRF 写请求、422/204 处理、成功后清空表单/CSRF/用户态并跳登录 |
| 路由 | `/reset-password` 加入 Nginx SPA 前缀；真实 Nginx 直开/刷新 200，未知静态路径 404 |
| 前端 | `pnpm test` **12 files / 65 passed**；`pnpm type-check` 通过；`pnpm build` 成功 |
| 后端 | `test_admin_accounts.py` + `test_p1_remediation.py` **20 passed，5.79 s**；`test_deploy_entrypoints.py` **5 passed** |
| 浏览器 | 真实 Nginx + 隔离栈恢复库 + Playwright 三上下文 **PASS**；禁用/启用、旧会话失效、匿名重置、新旧密码、凭据重放 422、普通用户守卫与刷新/404；截图为脱敏证据 |

限制：不含角色变更、独立撤销会话和邮件找回；完整 E2E、全量回归、压测、故障演练与 HTTPS 留到发版候选。回退方式为撤销本轮提交，无数据库迁移或后端接口变更。

**独立复核（`8a135d1`）**。`pnpm test` 65 项通过、`pnpm type-check` 通过。`tests/test_admin_accounts.py`、`tests/test_p1_remediation.py`、`tests_unit/test_deploy_entrypoints.py` 共 25 项通过。三个临时定向用例分别观察到首屏发出 0 次列表请求、离页后确认仍发 1 次凭据请求、禁用成功后旧列表把状态改回 `active`。本轮复核采用组件与替身测试，原同源浏览器结果保留于交付报告。下一步按 A10R 修复三项。

## A10R 管理页生命周期补修完成（2026-11-22）

| 检查 | 修复前 | 修复后 |
| --- | --- | --- |
| 首屏自动查询 | 组件挂载后 `listAdminUsers` **0 次**，显示空状态 | 挂载即请求第 1 页并展示账号；失败有重试 |
| 离页生命周期 | 确认框挂起离页后仍发出写请求；迟到响应可更新页面 | `deactivate()` 递增生命周期，确认后/CSRF 后/响应后校验；离页或会话变化不发请求、不更新 |
| 旧列表覆盖 | 禁用成功后被先前的列表响应改回 `active` | 写成功作废旧列表读取，状态保持 `disabled` |

- 定向 Vitest 修复前 **5 failed / 5 passed**，修复后 **10 passed**；全量 `pnpm test` **13 files / 70 passed**，`pnpm type-check` 与 `pnpm build` 通过。
- 真实 Nginx + 隔离栈恢复库浏览器走查：首屏自动加载 **20 行**；打开禁用确认后离页，未发出写请求、目标账号保持 `active`；结果 **PASS**。
- 后端接口与既有账号/部署 25 项回归未变。完整 E2E、压测、故障演练与 HTTPS 留到发版候选；回退方式为撤销本轮提交。

**独立复核（`75ece9c`）**。`pnpm test` 70 项通过，`pnpm type-check` 通过。两个临时用例失败：禁用成功作废第 2 页的在途查询，页码为 2 时仍显示第 1 页账号；真实 Vue Router 加载目标组件失败并留在账号页后，点击搜索未发出新请求。以上为组件和受控响应证据，浏览器与构建沿用 §17 的交付记录。按 A10R 剩余两项处理。

## A10R 分页与导航恢复完成（2026-11-22）

| 检查 | 修复前 | 修复后 |
| --- | --- | --- |
| 第 2 页刷新 | 写成功丢弃第 2 页在途 GET，页码 2 仍显示第 1 页账号 | 写成功按已提交搜索词与当前页码重新读取；第 2 页显示第 2 页账号，旧 GET 被丢弃，未提交搜索词不参与 |
| 导航失败恢复 | 懒加载失败后仍停留本页，但 `active=false`，搜索不再请求 | `onError`/`afterEach` 失败时 `reactivate()`；搜索恢复、新写操作可执行，旧请求/凭据仍失效 |
| 成功离页 | 正常卸载 | 仍由 `deactivate()` 保护，失败监听移除，不恢复已离开页面 |

- 新增用例修复前 **3 failed / 11 passed**，修复后 **14 passed**；全量 `pnpm test` **13 files / 74 passed**，`pnpm type-check` 与 `pnpm build` 通过。
- 新增真实 Vue Router 内存历史用例覆盖懒加载抛错、失败后搜索/新写操作、成功离页；分页用例覆盖 POST 与第 2 页 GET 的先后竞态及同页旧响应回归。
- 后端接口未变，A10 的 25 项账号/部署回归与 §17 浏览器证据沿用。完整 E2E、压测、故障演练与 HTTPS 留到发版候选；回退方式为撤销本轮提交。

**独立复核（`fef793a`）**。`pnpm test` 74 passed，`pnpm type-check` 通过。三个临时定向用例复现两个恢复竞态：恢复后旧 GET 的结果仍进入列表；已作废的旧状态写入或凭据发放请求返回时会清除同账号的新操作 pending。复核使用组件与受控 Promise，浏览器和构建沿用既有交付记录。

## A10R 在途请求保护完成（2026-11-22）

| 检查 | 修复前 | 修复后 |
| --- | --- | --- |
| 恢复后旧 GET | 旧成功结果把 `kept` 覆盖为 `old-result`；失败可覆盖错误 | `deactivate()` 递增列表序号，恢复后旧成功/失败均不更新列表、总数、错误或 loading；新搜索正常 |
| 旧写清理新 pending | 旧 status/reset 请求结束把同账号新 pending 清为 `null` | 每次写分配 `opId`，`finally` 仅清理本次；同一时序参数化覆盖两条写路径，第三次触发不再发请求，新写完成才释放 |

- 定向 Vitest 修复前 **3 failed / 15 passed**，修复后 **18 passed**；全量 `pnpm test` **13 files / 78 passed**，`pnpm type-check` 与 `pnpm build` 通过。
- 成功离页、导航失败后新操作、凭据不回填、分页刷新与已提交筛选用例全部保留。后端接口未变，A10/A10R 既有后端与浏览器证据沿用。完整 E2E、压测、故障演练与 HTTPS 留到发版候选；回退方式为撤销本轮提交。

**独立复核（`aa62e29`）**。`pnpm test src/composables/adminUsers.spec.ts src/views/admin/AdminUsersView.spec.ts` **18 passed**，`pnpm test` **78 passed**，`pnpm type-check` 通过。复核了离页时递增列表序号、写请求按本次 `opId` 清理的实现与前后时序断言。生产构建、后端与浏览器使用交付时的证据。A10R 验收结束。

## A11 题库练习进度与通过率完成（2026-11-22）

基线 `aa62e29`。契约先行：`docs/API_CONTRACT.md` §4.1/§4.2 增加 `my_practice_status` 与 `practice_status`，明确 401/422、`Cache-Control: private, no-store` 与分页前过滤；`docs/openapi.json` 从真实应用重新导出，`pnpm gen:api` 同步 `frontend/src/api/schema.d.ts`。

后端：

- `backend/app/schemas/problem.py` 新增 `PracticeStatus`，列表行 `my_practice_status` 必填可空。
- `backend/app/api/problems.py` 用 `EXISTS` 派生本人练习状态并在 `count`/分页前过滤；当前页公开通过率与本人状态各一次分组聚合，查询次数不随页大小增长；匿名只走公共分支。
- 通过率读取 `effective_run_id`，仅计 practice 且 verdict ∈ AC/WA/CE/TLE/MLE/OLE/RE，过滤管理员、禁用账号与非公开题；SE 与待判不计分子分母。
- 本人状态按 `problem_id` 汇总历史版本：有效 AC 为 solved；有 practice 提交但无有效 AC 为 attempted；无提交为 unattempted；比赛提交排除。

前端：

- `frontend/src/api/problems.ts` 增加 `PracticeStatus`、`practice_status`；标签 ID 全程字符串。
- `ProblemsView.vue` 登录后显示练习状态列与筛选；搜索回第 1 页；翻页/重试沿用已提交筛选；身份变化立即清空旧列表与个人筛选并重载；请求序号 + 身份绑定丢弃迟到响应；离页作废。

实测命令与结果（隔离测试栈 `fastapi-oj-test`，PostgreSQL 127.0.0.1:15432 / Redis 16379）：

| 命令 | 结果 |
| --- | --- |
| `python -m pytest tests/test_problem_progress.py -q -p no:cacheprovider` | 4 passed |
| `python -m pytest tests/test_public_problems.py -q -p no:cacheprovider` | 4 passed |
| `python -m pytest tests/test_stats_rankings.py -q -p no:cacheprovider` | 16 passed |
| `python -m ruff check app tests/test_problem_progress.py tests/test_public_problems.py` 与 `ruff format --check` | 通过 |
| `python -m mypy` | 75 source files，无问题 |
| `pnpm test` | 14 files / 83 passed |
| `pnpm type-check` | 通过 |
| `pnpm build` | 通过（仅既有 chunk 体积提示） |
| Playwright headless Chromium（`pnpm dev` + `python -m app`，种子写入隔离测试库） | 18/18 PASS |

浏览器路径：匿名题库（有通过率、无练习状态）→ 登录 alice → 练习状态列与筛选 → 已通过（12 条）→ 页大小 10 → 第 2 页（2 条，仍为已通过）→ 退出登录 → 公开题库恢复无个人状态列/筛选且仍可浏览。

未验项：完整 E2E、全量后端回归、压测、故障演练与 HTTPS 留到发版候选。回退方式为撤销本轮提交。

**独立复核（`3d94f72`）**。隔离 PostgreSQL/Redis 中既有题库和榜单 24 项通过，Vitest 83 项、`pnpm type-check`、Ruff check 与 mypy 通过。临时后端用例在题目行查询后由独立事务提交 AC→WA，`practice_status=solved` 响应仍含 `attempted` 行；临时前端用例使用实际 `apiFetch` 和可控网络响应，切至 B 后补回 A 的 401，B 被清空为匿名。`uv run --frozen ruff format --check app tests/test_problem_progress.py tests/test_public_problems.py` 指出 `problems.py` 需格式化。浏览器与构建采用交付证据，临时用例已删除，本轮启动的隔离容器已停止。

## A11R 题库快照与迟到会话响应补修完成（2026-11-22）

基线 `3d94f72`。两处竞态均先以定向回归确定性复现，再修复；未变更 API 字段、状态枚举、分页、缓存头与公开统计口径。

### 1. 列表响应统一快照

- 复现：`test_list_response_uses_single_snapshot` 在“题目行查询之后、公开计数与本人状态聚合之前”用独立事务把有效 AC 重判为 WA 并提交。基线 `practice_status=solved` 响应 `total=1`，但该行 `my_practice_status=attempted`（断言失败）。
- 修复：`list_problems` 先结束身份解析所在的请求事务（失效会话清理随事务提交），以 `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ` 开启列表专用事务，再执行 `count`、行、标签、公开计数与本人状态查询；同一响应的全部语句共用首条列表 SQL 建立的快照。查询次数上界不变（新增 1 条事务设置语句），超出末页 `total`、标签与按 ID 升序保持。
- 验证：修复后同一响应 `total=1`、`my_practice_status=solved`、`accepted_count=1`、`submission_count=2`；下一次请求 `total=0`，未筛选行为 `attempted`、`accepted_count=0`。

### 2. 题库列表 401 服从请求有效性

- 复现：旧账号 A 的 `practice_status` 请求在切换到 B 后才返回 `SESSION_EXPIRED`；`parseResponse` 先于页面代次检查触发全局处理器，把 B 清空为匿名。
- 修复：`apiFetch` 新增 `notifyUnauthorized` 选项（默认 true），`listProblems` 透传；`ProblemsView` 以 `notifyUnauthorized: false` 发起列表请求，并在请求序号与身份校验之后自行处理 401：当前有效请求清空登录态，由身份监听回到公开列表；旧身份、旧请求与卸载前请求的 401 直接丢弃；其他 HTTP 调用保持既有全局 401 处理。
- 验证：`api/problems.spec.ts` 3 项走真实 `apiFetch`/`listProblems` 并替换 `fetch` 响应；`ProblemsView.spec.ts` 新增 2 项（当前有效 401、旧身份迟到 401），原 5 项保留。

### 实测命令与结果

| 命令 | 结果 |
| --- | --- |
| `python -m pytest tests/test_problem_progress.py tests/test_public_problems.py tests/test_stats_rankings.py -q -p no:cacheprovider` | 25 passed |
| `python -m ruff check app tests/test_problem_progress.py tests/test_public_problems.py` | 通过 |
| `python -m ruff format --check app tests/test_problem_progress.py tests/test_public_problems.py` | 77 files already formatted |
| `python -m mypy app` | 75 source files，无问题 |
| `pnpm vitest run src/views/ProblemsView.spec.ts src/api/problems.spec.ts` | 10 passed |
| `pnpm test` | 15 files / 88 passed |
| `pnpm type-check` | 通过 |
| `pnpm build` | 通过（仅既有 chunk 体积提示） |

未验项：完整 E2E、全量后端回归、压测、故障演练与 HTTPS 留到发版候选。回退方式为撤销本轮提交。

**独立复核（`1c4efe3`）**。`uv run --frozen python -m pytest -q -x tests/test_problem_progress.py tests/test_public_problems.py tests/test_stats_rankings.py` **25 passed，23.73 s**。`pnpm test src/views/ProblemsView.spec.ts src/api/problems.spec.ts` **10 passed**，`pnpm test` **88 passed**，`pnpm type-check`、锁定版 Ruff check、Ruff format --check 与 mypy 通过。生产构建和浏览器采用交付时的证据。

## A12 比赛后台选题与版本绑定完成（2026-11-22）

基线 `1c4efe3`。创建与编辑比赛复用同一题目绑定编辑器；绑定 ID 改为十进制字符串输入并兼容旧 JSON 整数。未改变公开比赛读取、权限、审计与已开始锁定规则。

### 后端

- `app/schemas/contest.py` 新增 `BindingId`：十进制字符串（兼容 JSON 整数），范围 `1..9223372036854775807`，0、负数、越界、前导零、十六进制/科学计数与非数字返回 422 `VALIDATION_ERROR`；OpenAPI 输入类型为 string，响应继续字符串序列化。
- `app/services/contest_service.py` 的 `publish_contest` 补充题目归档校验：草稿保存后题目被归档时返回 422，草稿状态保持 `draft`。
- `API_CONTRACT.md` §7.4 增加绑定编号约定；`docs/openapi.json` 从真实应用重新导出，`pnpm gen:api` 同步前端类型。

### 前端

- `components/contestBindings.ts`：稳定行键、标号生成、1–30 行与标号校验、直接以字符串构造 `ContestProblemWrite`。
- `components/ContestProblemBindings.vue`：管理题库分页搜索（保留私有已发布题）、按需加载版本并预选当前发布版、切换题目立即清空版本、旧请求按行键/题目/序号丢弃、上移下移保留绑定。
- `AdminContestsView.vue` 与 `AdminContestDetailView.vue` 复用该组件；创建弹窗关闭即卸载，详情按比赛 ID 重建；保存继续走 `authStore.write`，防连点并保留服务端错误与编辑内容。

### 实测命令与结果

| 命令 | 结果 |
| --- | --- |
| `python -m pytest tests/test_contests.py -q -p no:cacheprovider` | 20 passed |
| `python -m ruff check app tests/test_contests.py` / `ruff format --check` | 通过 |
| `python -m mypy app` | 75 source files，无问题 |
| `pnpm vitest run src/components/contestBindings.spec.ts src/components/ContestProblemBindings.spec.ts` | 8 passed |
| `pnpm test` | 17 files / 96 passed |
| `pnpm type-check` | 通过 |
| `pnpm build` | 通过（仅既有 chunk 体积提示） |
| Playwright headless Chromium（管理题库种子写入隔离测试库） | 12/12 PASS |

浏览器路径：管理员登录 → 新建比赛 → 按 slug 搜索私有已发布题 → 预选 v2 后改选历史 v1 → 添加公开题 → 上移 → 创建草稿 → 重开详情（顺序 B/A、历史 v1 保留）→ 发布。服务端回读 `status=published`、`{B#1 pid=2 vid=3}`、`{A#2 pid=1 vid=1}`。

未验项：完整 E2E、全量后端回归、压测、故障演练与 HTTPS 留到发版候选。回退方式为撤销本轮提交。

**独立复核（`10a5e7c`）**。`test_contests.py` 20 项通过，`pnpm test` 96 项通过，选题定向 8 项、类型检查及锁定版 Ruff、mypy 通过。后端首跑遇隔离库残留测试账号，测试夹具清理后核对空表，重跑通过。三个临时组件用例复现：A 详情晚到时覆盖 B；在 A 保存等待 CSRF 期间切到 B，随后模拟 API 收到 B 的目标 ID 与 A 的表单；重选同一题时 v1 自动切到 v2。构建和浏览器采用交付证据，临时用例已删除，本轮启动的隔离容器已停止。

## A12R 切赛与历史绑定补修完成（2026-11-22）

基线 `10a5e7c`。仅调整比赛详情页的请求有效性与绑定组件的重选行为，未变更 API、数据模型与权限。

### 1. 详情页切赛有效性

- `AdminContestDetailView` 新增页面代次：切换比赛或卸载时递增，清空旧 `contest` 与表单并复位操作 loading。
- 详情 `GET` 的成功、失败与 `finally` 仅在代次与比赛 ID 仍匹配时更新；详情返回前 `pageReady=false`，保存/发布/取消入口不可用。
- 用例：A 的 GET 挂起 → 切 B（B 展示前无提交按钮）→ 释放 A，标题与绑定仍为 B。

### 2. 操作目标固定与确认/CSRF 复检

- 保存、发布、取消在发起时捕获 `targetId` 与 `pageSeq`；`store.write` 回调在 CSRF 获取/刷新后、发送前调用 `assertPage`，CSRF 重试仍使用原 ID。
- 确认弹窗返回后先检查页面仍归本次操作所有；已发送请求的响应与 `finally` 仅更新仍拥有该操作的页面，迟到错误不写入新页。
- 用例：A 保存等待 CSRF 时切 B，不发出 PATCH 且 B 保持原数据；取消确认挂起时切 B，不调用取消；已发送保存的迟到响应不覆盖 B。

### 3. 重选同题保留历史版本

- `chooseProblem` 比较选中的 `problem_id`：相同则仅刷新标题/编号并保留 `versionId/versionNo`；确实换题才清空版本、预选当前发布版。
- 组件用例以已绑定 v1、当前发布 v2 重选同题，版本保持 v1 且不重复请求；换题倒序响应与上下移动用例继续通过。

### 实测命令与结果

| 命令 | 结果 |
| --- | --- |
| `pnpm vitest run src/views/admin/AdminContestDetailView.spec.ts src/components/ContestProblemBindings.spec.ts` | 10 passed |
| `pnpm test` | 18 files / 101 passed |
| `pnpm type-check` | 通过 |
| `pnpm build` | 通过（仅既有 chunk 体积提示） |
| Playwright headless Chromium（两场草稿比赛种子写入隔离测试库） | 6/6 PASS |

浏览器路径：比赛甲（绑定历史 v1）→ 重选同一私有题仍为 v1 → 保存后仍 v1 → 切比赛乙显示乙与公开题 → 回切甲仍为 v1。服务端回读 `contest=1 A:1/1/v1`、`contest=2 A:2/3/v1`。

未验项：完整 E2E、全量后端回归、压测、故障演练与 HTTPS 留到发版候选。回退方式为撤销本轮提交。

**独立复核（`d398937`，2026-11-23）**。`pnpm test src/views/admin/AdminContestDetailView.spec.ts src/components/ContestProblemBindings.spec.ts` **10 passed**，`pnpm test` **101 passed**，`pnpm type-check` 通过。切赛时的详情、等待 CSRF 的保存、取消确认、已发送保存的迟到结果与重选同题均有用例覆盖。构建和浏览器采用交付时的证据。

## A8.9 首个发版候选验证完成（2026-11-23）

候选基线 `d398937`，在 WSL2 生产 Compose 隔离栈 `oj-rc` 完成验收；详情、命令与证据见[交付报告](DELIVERY_REPORT.md) A8.9 章节。

### 1. 启动与门禁

- 空库启动 + 单迁移容器退出 0；HTTP/HTTPS `live`/`ready` 均 200。
- 后端 `pytest -q tests tests_unit` **344 passed / 56 skipped（117.39 s）**；真实判题 `OJ_REAL_JUDGE=1` 跑 `test_judge_real.py test_p5_worker.py` **28 passed（45.12 s）**；备份用例 **25 passed（107.67 s）**。
- Ruff、`format --check`、mypy、`uv lock --check` 通过；前端冻结锁文件安装、**101 passed**、类型检查和生产构建通过。
- 候选提交、两个锁文件 SHA256、镜像 ID/digest、PostgreSQL 17.11、Redis 7.4.12、go-judge v1.14.0（g++ 13.3.0 / Python 3.12.3）均已记录。

### 2. HTTPS 与浏览器闭环

- `tls` nginx 1.27-alpine 同源 HTTPS：`oj_session` 为 `HttpOnly; SameSite=Lax; Secure`；无/错 CSRF 分别 403 `CSRF_TOKEN_MISSING`/`CSRF_TOKEN_INVALID`；登录限流 429，伪造 XFF 无效。
- 管理员：选题加题→上下移→保存→重开绑定保持→发布；批量重判比赛提交 generation 2 AC；开赛后只读且 PATCH 409；禁用/启用账号、发放一次性凭据。
- 用户：注册→练习提交 AC→题库“已通过”与练习榜→比赛报名→私有题 AC→比赛榜；重置密码后新密码可登录、旧密码被拒。
- 权限：匿名私有题 404；匿名与他人源码 404；他人访问私有题 404。截图见 `docs/rc-evidence/`。

### 3. 容量

- 1,000 题 / 10,000 提交 / 100 账号（SQL 种子，60 个受控会话）。
- 50 并发混合读取：**182.9 rps，p95 448.4 ms，0 错误**，达到 500 ms 目标。
- 100 并发：**p95 1,112.9 ms**，0 错误，未达目标；backend 单 API 进程 CPU 89.8–96.8%，为瓶颈，建议 `--workers`/多副本扩容后复测。
- 20 次/秒提交 30 s：600 次尝试，480 受理（120 次 429 账号间隔限流），480/480 AC、0 SE、attempts 均 1；等待 p95 40.98 s，执行 p95 0.29 s；持续判题时比赛榜 6.3–18.6 ms。

### 4. 故障恢复与备份切换

- 判题中强杀 Worker：租约回收后重试，attempts=2，约 77 s 终态 TLE，单一 run。
- Redis broker 丢失：约 60 s 后 Dispatcher 重投，67 s 终态 AC，attempts=1，单 run、2 条 outbox。
- go-judge 重启后提交 1 s 内 AC。
- 备份 0.26 s（users 103 / problems 1002 / submissions 10485 / suites 3 / cases 6，逐文件 SHA256）；恢复 0.76 s 到空库与卷内新目录，计数与哈希一致；重建练习榜 102 条、比赛榜 1 条；恢复目标 API/Worker 对历史比赛提交重判 generation 3 AC，仍绑定私有题 v1。

### 5. 结论、限制与回退

候选范围内无上线阻断缺陷，可作首个发版候选。已知限制：100 并发 p95 超 500 ms；Windows 原生判题本轮未重跑（MLE/RE 待验证）；容量数据为 SQL 种子；外层 TLS 代理未单独验证。回退：保留 `rc-d398937` 镜像与备份 `rc-20261123T0445Z`，按交付报告 A8.9 §7 恢复上一镜像/数据。

## A8.9 容量复测完成（2026-11-23）

候选源码 `d398937` 未变，仅补充容量实验。使用同一 RC 镜像、HTTPS 入口、真实题 `rc-plus` 与真实测试集，未放宽限流。

### 1. 20 次/秒提交受理（120 账号）

- 120 账号各 5 次、间隔约 6 秒；起始待判 0；独立幂等键。**600/600 受理（202）**，无 429/4xx/5xx；受理 p95 32.3 ms；首末受理 29.91 s、**20.06/s**。
- 终态 600/600 AC、0 SE、generation=1、attempts=1、单提交单 run；outbox 600 条无重复；等待 p95 55.18 s、执行 p95 0.29 s。
- 上一轮 480/600 是 60 账号 3 秒间隔触发账号限流（120 次 429），不作为容量结论。

### 2. 读取容量：1 vs 2 API

固定 2 个客户端进程、同一 TLS 入口；2 API 各 10+10 连接，与单 API 20+20 总预算一致。

| 配置 | 50 并发 p95 | 100 并发 p95 | 实测吞吐 |
| --- | --- | --- | --- |
| 1 API | 548.9–674.1 ms | 1,313.7 ms | 约 141–148 rps |
| 2 API | **360.0–441.1 ms** | 1,108.4 ms | 约 234–277 rps |

资源：1 API 100 并发 backend CPU 94–99%、PG 46–63%、47 连接；2 API 100 并发各 API 94–98%、PG 89–99%、47 连接；2 API 50 并发各约 95%、PG 98–106%。`max_connections=100`，API 合计 40、worker/dispatcher 各 20+20，采样峰值 49，无 pool timeout 日志；应用未暴露池等待指标。

### 3. 混合窗口（50 读 + 20/s 写）

读 6,202 请求、205 rps、p50 225.7 ms、**p95 574.8 ms**、p99 851.1 ms、0 错误；提交 600/600 受理、600 AC、0 SE，受理 p95 711.7 ms，等待 p95 65.18 s、执行 p95 0.37 s；PG CPU 127–150%。50 并发在持续判题下 p95 略高于 500 ms。

### 4. 结论与配置

- 上线读取容量按 **2 API + 50 并发**（空闲 p95 360–441 ms）先行；100 并发需继续扩容 API/数据库并复测。
- 受理按 120 账号、6 秒间隔、20 次/秒验证为 600/600。
- 2 API 只存在于临时 Compose override（`override-2api.yml` + `oj-lb.conf`），未进入候选源码；已回退单 API 配置。候选仍为 `d398937`。

**证据复核（`4b28c61`）**。`f409694` 记录复测，`fc59e9b` 补充分路由指标，`4b28c61` 补充单 API 50 并发重复样本。候选源码、部署默认配置和锁文件仍为 `d398937` 版本。`%TEMP%\oj-rc` 保留测量脚本和原始汇总，已核对单/双 API 读取及混合窗口延迟；当前 `submission-120.json` 保存最后一次混合窗口的 600 次受理、19.87 次/秒、p95 711.7 ms。单独受理窗口的 20.06 次/秒和 p95 32.3 ms 使用已提交的报告记录。候选 HTTPS 使用自签证书，目标证书信任与实际上线代理链待验证。

## 本机试用反馈

2026-11-23 开始记录。试用期间收集现象与复现线索，集中出方案和修复。以下条目均待处理。

第一轮修订已交付（`0e217f3`，父 `4b28c61`）；A13 独立复核补修已交付（本轮提交），见 [验收 A13](ACCEPTANCE_CHECKLIST.md#a13-本机试用第一轮修订)、[A13R](ACCEPTANCE_CHECKLIST.md#a13r-a13-独立复核补修) 与 [方案第 7 节](LOCAL_TRIAL_REMEDIATION_PLAN.md#7-a13r-独立复核补修)。

### 注册成功后又提示用户名已被使用

- 现场现象：本机预览注册后已自动登录并跳到首页，同时出现「注册成功，已自动登录」和「用户名已被使用」。仅凭截图无法确定实际触发方式或请求次数。
- 源码核对：`RegisterView.vue` 同时绑定表单 `submit` 和确认密码框的 `keyup.enter`。`onSubmit` 设置了按钮加载状态，但入口未用 `loading` 拦截重复调用。若同一用户名的两次请求都到达后端，一次可成功注册，另一次按契约返回 `409 USERNAME_TAKEN`。回车、重复点击、点击和回车混用留待复现确认。
- 后续验收：单次注册操作只发一次请求并显示一次结果，响应慢时重复操作无副作用，实际失败后可以重试。已有账号再次注册仍按契约提示用户名占用。

### 有写入副作用的按钮待排查

- 复用注册场景排查登录、提交代码、报名、发布、重判、发放密码重置凭据等入口。覆盖快速连点、连续回车、慢请求和失败重试，核对请求、提示及实际写入结果；提交和重判沿用已有的幂等契约。
- 发送验证码作为同类需求记录。当前版本未接入验证码发送，后续若接入，验收发送中拦截连点、重发冷却、服务端限流及防重复发送。

### 首页残留旧阶段文案

- 登录后首页仍展示「题库与排行榜正在建设中（P2/P4 阶段交付）」，两个模块已可用。与本轮体验反馈一并处理。

### A+B 演示题显示破图和重复标题

- `seed-demo` 在 `backend/app/cli.py` 的 `DEMO_STATEMENT` 里内置了指向 `static.example.com/aplusb.png` 的占位图片，本机题目页因此显示破图和「示意图」。题面 Markdown 和页面外层还各自显示了「题目描述」。
- 后续清理演示题源文中的占位图和重复标题。已导入的演示题按现有题目版本流程更新，保留历史提交与比赛的版本绑定，保留正常题目的 Markdown 图片支持。

### 提交后留在题目页看评测结果

- 试用时练习题一提交就跳到独立详情页，想改代码或再提交得返回题目。源码确认练习和比赛题目页都会在受理后主动跳转。
- 期望：提交受理后留在原题页面，编辑器旁或下方显示本次提交的排队、评测、最终结果与通过测试点数。草稿和编辑位置保留，用户可以边等边改代码。详细测试点、编译日志与历史源码仍可从「查看详情」打开。
- 统一方案时一并覆盖练习和比赛入口，比赛内联结果沿用比赛权限。后续验收连续提交、切题或离页时，旧结果不会覆盖当前结果，也不会留下多余轮询。

### 顶部导航和个人入口过于分散

- 当前「我的」「设置」「用户名」「退出登录」平铺在顶栏，个人统计与账号编辑要从两个顶栏入口分别找。
- 方向：左侧品牌回首页，主导航集中为题库、比赛、提交记录和排行榜。右侧用户名作为统一账号入口，菜单提供「个人中心」「账号设置」「退出登录」。个人中心展示练习统计、已通过题目和自己的提交入口，也能进入资料与密码设置。用户公开页继续按现有权限展示公开资料与统计。


## 本机试用第一轮修订（2026-11-23）

代码基线 `d398937`，工作树含 `4b28c61` 的容量文档。方案见 [LOCAL_TRIAL_REMEDIATION_PLAN.md](LOCAL_TRIAL_REMEDIATION_PLAN.md)，验收见 A13。

### 已完成

| 项 | 实现 |
| --- | --- |
| 注册/登录/设置防重入 | 统一表单 submit，入口同步占用 loading，移除 Enter 双入口；离页/切号后迟到响应不提示不跳转 |
| 题目页内评测 | 新增 `InlineSubmissionResult.vue`，练习与比赛共用；202 后原地显示状态、判定、资源、通过点数、上次有效结果与详情链接；`useRunPolling` 2s/5s、终态/隐藏/卸载停止 |
| 提交幂等与归属 | 202 后重置键；网络重试与 CSRF 刷新复用原键；发送前复核账号/题目/比赛/语言/源码；旧响应与旧 401 失效 |
| 演示题与首页 | 删除占位图与重复标题；首页删除旧阶段文案并增加入口；隔离库 seed 幂等 |
| 顶栏与个人中心 | 主导航四项、账号菜单三项、管理员分组；个人中心增加账号设置；键盘 Esc、390px、长昵称 |
| 管理写操作 | 补齐题目保存/发布/上传/归档、比赛发布、取消报名、重判与榜单重建的在途守卫和目标复核；保留账号管理既有保护 |

### 实际验证

- 前端：`pnpm test` **21 files / 118 passed**；`pnpm type-check`、`pnpm build` 通过。
- 后端：`ruff check`、`ruff format --check`（114 files）、`mypy app`（75 files）通过；`pytest -q tests_unit` **51 passed**；隔离空库 `seed-demo` 发布干净题面，重复执行不新增版本。
- 浏览器（生产构建同源入口 + Windows go-judge v1.14.0）：alice 练习 C++ 真实 AC，URL 保持 `/problems/a-plus-b`，结果区 `通过 2/2`，详情页可用；比赛题真实 AC，URL 保持 `/contests/1/problems/A`，详情链接到比赛提交；导航四项、账号菜单三项、个人中心设置入口、390px 无横向溢出；相同源码二次主动提交得到 #4/#5 两个编号。
- 未跑：完整后端全量、Linux E2E、发版压测与故障演练按下一发版候选集中执行。

### 下一步

等待独立验收本轮修订；通过后按目标部署配置和负载确定上线容量，再进入下一发版候选的完整回归。

### A13 独立复核（`0e217f3`）

复跑 `pnpm test` 得 21 文件 / 118 项通过，`uv run --frozen pytest -q tests_unit` 得 51 项通过。另用受控响应和假定时器验证三个现有用例未覆盖的边界，三项均复现。

| 问题 | 复现与结果 | 复验要求 |
| --- | --- | --- |
| 迟到资料保存覆盖新账号 | 用真实 Pinia store 挂起账号 A 的昵称 PATCH，切换并登录账号 B，再返回 A 的成功响应。`updateNickname` 把 `user.id` 从 B 改回 A。 | 在 store 落状态前确认会话归属；旧成功和旧 401 不能改变新账号的登录态，真正有效的保存仍会更新昵称。复查改密和退出的会话写入。 |
| 离开题目后台后仍发出归档 | 打开题目 A 的归档确认，卸载页面，再完成确认。`archiveProblem(A)` 仍被调用一次。 | 在确认之后和获取 CSRF 之后、实际发送之前复检页面、账号与目标。用同类时序核对保存、发布和上传。 |
| 不可读的评测详情持续轮询 | 模拟当前内联详情返回 404，推进 6 秒，累计请求 4 次。 | 403/404 权限或资源终止时停止后台轮询，暂时网络错误仍可恢复；重试读取只发 GET。 |

A13 主流程的 Windows 浏览器证据沿用交付记录。上述边界补修并复验后再关闭独立验收。

A13R 已交付（本轮提交，父 `0e217f3`），见 [实施方案第 7 节](LOCAL_TRIAL_REMEDIATION_PLAN.md#7-a13r-独立复核补修)、[验收 A13R](ACCEPTANCE_CHECKLIST.md#a13r-a13-独立复核补修) 和 [执行 Prompt 第 16 节](AI_EXECUTION_PROMPTS.md#16-a13r-独立复核补修-prompt)。


## A13R A13 独立复核补修（2026-11-23）

代码基线 `0e217f3`，父提交 `4b28c61`。方案见 [LOCAL_TRIAL_REMEDIATION_PLAN.md §7](LOCAL_TRIAL_REMEDIATION_PLAN.md#7-a13r-独立复核补修)，验收见 A13R。

### 已完成

| 项 | 实现 |
| --- | --- |
| 会话归属 | `updateNickname`/`logout`/`changePassword` 捕获会话版本与用户 ID；首次 CSRF、刷新重试、写入 store 前复核；旧响应返回 `null/false`，不提示不导航；旧 401 走 `notifyUnauthorized:false` 由调用方先判归属；CSRF Promise 旧 finally 不释放新请求 |
| 后台题目 | 页面 lifecycle + 会话代次 + 管理员角色 + 题目 ID 绑定，版本动作再绑版本 ID；路由复用清空并重载；归档确认后、CSRF 后、发送前复核；保存/发布/新建/上传/草稿绑定同规则；上传返回已切版本不再绑定 |
| 页内轮询 | 当前 403/404 显示错误并停止；6 秒与可见性变化不再 GET；手动重试只 GET 且单在途；网络故障可恢复；旧 401 不影响新账号 |

### 实际验证

- `pnpm test` **23 files / 142 passed**；`pnpm type-check` 通过；`pnpm build` 通过（Monaco chunk 告警沿用）。
- `authSession.spec.ts` **13 passed**，覆盖旧昵称 200/401、同号重登、当前保存/401、CSRF 刷新一次、旧 finally、旧退出/改密 200/401、正常退出/改密。
- `AdminProblemDetailView.spec.ts` **6 passed**，覆盖离页确认、确认后 CSRF 挂起切题、保存等待 CSRF 切题、上传切版本不绑定、有效归档与取消重试。
- `InlineSubmissionResult.spec.ts` **10 passed**，覆盖 403/404 停止、6 秒/可见性、手动重试单请求、网络恢复终态、迟到 401。
- 后端本轮无改动，沿用 A13 的 `tests_unit` 51 passed、Ruff 114 文件、mypy 75 文件记录。
- 浏览器：本轮未重启隔离栈，三个竞态由受控 Promise/假定时器覆盖；A13 真实 Windows go-judge 证据继续有效，浏览器故障注入列为待跑。

### 下一步

等待 A13R 独立复核；通过后关闭 A13，再按目标部署配置和负载进入下一发版候选。

### A13R 独立复核（`b678fe2`）

独立复跑 `pnpm test`，23 文件 / 142 项通过，`pnpm type-check` 通过。原来三条复现已有回归覆盖并全绿。用额外的受控 Promise 验证以下边界，三项仍失败。本轮故障复现在组件与 HTTP 替身中执行。

| 问题 | 复现与实测结果 |
| --- | --- |
| 新建版本后切题可保存到错题 | 在题目 A 新建草稿（版本 12）后挂起 `refreshVersions()`，切到题目 B 并加载版本 21，再让 A 的刷新返回。B 显示 A 的草稿，点击保存调用的是 `updateVersion('12', ...)`，预期为 21。旧 `newVersion` 操作在刷新返回后以当前页默认参数调用了 `selectVersion`。 |
| 后台旧请求 401 注销新账号 | 挂起后台题目 GET，离页并登录 B，再让旧请求返回 `401 SESSION_EXPIRED`。真实 Pinia store 的 `user.id` 从 B 变成空。`apiFetch` 在组件校验请求归属前通知全局 401 处理器。 |
| 同账号新会话仍受旧评测 401 影响 | 页内评测 GET 挂起时，仅增加会话代次，用户 ID 相同，再让旧请求返回 `401 SESSION_EXPIRED`。`expireSession()` 被调用一次，预期为 0。页内判断只检查用户 ID。 |

先关闭错题写入及两种旧 401 路径，再复核 A13R。正式浏览器故障注入和发版测试沿用原计划。

### A13R 收尾（2026-11-24）

基线为 `b678fe2`。三条复现已由前端定向测试覆盖。验收断言见 [A13R 收尾验收](ACCEPTANCE_CHECKLIST.md#a13r-收尾验收)。

- 后台题目新建草稿后使用原页面、账号及会话归属刷新详情，由详情内的草稿信息选版。版本读取校验版本及所属题目，保存等动作核对当前加载的题目与版本。原复现下保存目标为 B 的 21；正常留在原题时加载并选中新草稿。
- 后台题目读写和数据包上传收到 401 时先检查请求归属，再决定是否通知全局会话处理器。离页的旧请求不会清理新会话，当前请求仍可触发会话失效。
- 练习与比赛的提交及页内评测同时绑定账号与会话代次。同账号重新登录后旧结果退出轮询、旧 401 不清理新会话；回归验证了练习页保留草稿并可继续提交。
- 定向 Vitest **5 files / 47 passed**，`pnpm test` **23 files / 148 passed**，`pnpm type-check` 和 `pnpm build` 通过。生产构建仍提示 Monaco 体积。使用受控响应和真实前端 HTTP 封装验证竞态；真实浏览器故障注入、发版压测与故障演练待跑。

## 正式版开发顺序

基线为 `93ba57f`。首发面向真实用户刷题与小规模比赛。由用户主流程打磨、邮箱账号闭环、目标环境试运行三个批次推进。

| 批次 | 交付与验收 |
| --- | --- |
| 第一批 用户前台 | 先统一导航、页面宽度、字体与状态样式。首页给出刷题和比赛的直接入口；题库突出搜索、筛选与通过状态；桌面做题页把题面、编辑器和页内评测放在一起，窄屏保证读题、作答、查看结果均可用。收尾统一提交记录、排行榜和个人中心。验收以桌面和 390 px 上走通找题、编辑、提交、看结果和继续作答为主，覆盖加载、空数据、失败重试和键盘操作。 |
| 第二批 邮箱账号 | 为新账号增加邮箱验证，已验证邮箱可用于自助找回密码。老账号保留用户名登录，登录后可绑定邮箱。邮箱仅用于账号流程，公开资料和榜单继续显示用户名或昵称。先修订账号契约，再做迁移、验证邮件、绑定和找回。验收过期、重复消费、发送连点与冷却、服务端限流，以及找回接口的统一响应；在试运行前使用测试账号验证真实邮件收发。 |
| 第三批 上线试运行 | 准备可公开使用的一组入门题、专题题和首场小赛。用目标 Linux 环境、正式域名与浏览器受信 HTTPS 验证完整流程、备份恢复、判题与邮件故障可见性。PostgreSQL、Redis 和判题入口使用私有网络。并发与比赛规模以目标机混合压测为准，沿用 A8.9 作为对照。先小范围开放再扩大。 |

### 第一批 用户前台交付

- 首页读取实际入门题和正在进行、即将开始的比赛。导航高亮详情所属栏目。题库提供可用键盘提交的搜索筛选表单、真实链接和窄屏列表。提交记录、比赛列表、练习榜、个人中心使用统一的标题、配色与表格样式。
- 练习题和比赛题共用做题布局。桌面并排显示题面和 Monaco 编辑器，右栏保留结果。窄屏提供题面、作答和结果切换，提交受理后在作答页打开结果，「继续作答」回到原编辑器。页面区域切换不会卸载正在使用的 Monaco 或评测轮询。
- `pnpm test` 为 **23 files / 148 passed**；`pnpm build` 完成类型检查和生产构建，保留既有 Monaco 体积告警。`git diff --check` 全绿。
- 生产构建经 `127.0.0.1:15173` 同源预览，在隔离 PostgreSQL 17.6、Redis 7.4 和 Windows go-judge v1.14.0 上用 Playwright Chromium 走查。1440×900 首页读取真实题目及比赛，题库回车搜索，编辑 C++ 后受理 202 并在原题显示 AC 2/2。390×844 切题面再回作答时 Monaco 实例及草稿保留，第二次练习提交 AC 后切到结果，可继续作答；比赛报名后提交 AC，详情链接为比赛专用路径。移动端检查首页、题库、比赛列表、提交记录、排行榜和个人中心无页面横向溢出。另验证题库无匹配、网络失败、重试恢复，无未捕获页面错误。
- 预览和截图位于隔离本机环境。截图在 `C:\Temp\oj-v1-ui-d3c44dc3`，包括 `home-desktop.png`、`problems-desktop.png`、`workspace-desktop.png`、`mobile-editor.png`、`mobile-result.png` 和 `mobile-contest.png`。真实部署的 Linux 运行、上线前容量和故障验收仍按第三批计划推进。

下一批为邮箱账号。先定稿新用户验证、老用户绑定和自助找回的接口与账号迁移策略。

### 第二批 邮箱账号交付

- 生产新账号通过邮件验证码注册。已有账号仍可用户名登录，能在个人设置用当前密码绑定验证邮箱。找回密码使用独立页面，完成后撤销全部旧会话。管理员一次性凭据继续适用。邮箱只在本人邮箱接口和账号设置中返回。
- 验证码按邮箱、用途与浏览器会话绑定，默认 10 分钟有效。发码受地址共享冷却及 IP、全站限流保护。PostgreSQL 保存短期挑战与发信状态，API 后台通过 SMTP 投递。无邮件配置时生产注册返回 503。邮件配置和恢复演练见 [运维手册](OPERATIONS.md#9-邮件账号运维)。
- PostgreSQL 17.6 隔离实例验证 `alembic upgrade 0005_ops` 后插入旧账号，再执行升级、降级、升级。原账号和空邮箱均保留。Compose 生产配置通过 `docker compose --env-file deploy/.env.prod.example -f deploy/compose.prod.yml config --quiet`。
- Playwright 使用本机 Chrome、Vite 同源预览、FastAPI、隔离 PostgreSQL/Redis 和本地 SMTP 捕获器走通 390 px 邮箱注册、老账号登录和绑定、390 px 找回并重试登录。确认旧会话和旧密码失效，新密码可登录。另以延迟响应走查键盘焦点、自动填充属性、窄屏和连点，只产生一次发码 POST。
- `uv run --frozen pytest -q tests tests_unit` 在隔离 PostgreSQL 17.6 / Redis 7.4 下为 378 passed / 31 skipped（294.90 秒）。账号定向 pytest 95 项通过，含 7 项新增邮箱回归。前端 `pnpm test` 24 文件 / 151 项通过，`pnpm type-check`、`pnpm build`、`pnpm gen:api`、后端 Ruff、mypy 和 `uv lock --check` 通过。Monaco 保留已有体积告警。
- 正式邮件服务商未配置。追加的 Nginx 容器运行检查遇到 WSL `ERROR_NO_SYSTEM_RESOURCES`，本轮浏览器验收使用 Vite 同源预览。真实投递、正式域名与受信 HTTPS 的注册和找回，按第三批试运行在目标环境验收。
- 本机预览反馈已处理。登录页底部同排展示「注册」和「忘记密码」，管理员凭据从找回页进入。`pnpm test` 151 项通过，`pnpm build` 通过。Playwright 在 1440×900 和 390×844 核实布局、键盘焦点以及找回页到凭据页的导航。独立预览库已初始化管理员并验证管理接口。
- 本机预览第二轮反馈。旧标签页记录了题库、设置和四个管理页面的动态模块加载错误，发生在重新构建后。路由遇到资源加载错误会完整打开目标页一次，保留查询和锚点，失败仍持续时给出刷新提示。练习和比赛题页在 `pagehide` 保存草稿。Nginx 的 HTML 入口增加 `Cache-Control: no-cache`。
- 默认提交列表在分页前排除管理员提交，普通访客直访问管理员提交详情返回 404。管理员保留本人测试提交列表、详情及运维评测查询。练习榜和比赛榜继续排除管理员。
- 已在用户原 Chrome 标签页走通题库、题目管理、比赛管理、用户管理、运维、账号设置。管理员的提交 #2 在本人列表可见，切回公开列表后仅有普通账号的 #1。后端提交、比赛、榜单和运维定向 pytest 81 项通过。前端 Vitest 154 项通过，API 类型和生产构建通过。生产 Nginx 语法验证遇到 WSL `ERROR_NO_SYSTEM_RESOURCES`，留到目标环境复跑。

### 整题 ZIP 导入 V1（2026-11-25）

- 「管理 → 题目管理」新增「导入整题 ZIP」。管理员可下载示例，也可将 [整题 ZIP 规范和出题提示词](PROBLEM_PACKAGE.md) 交给 AI 生成题包。ZIP 包含 `problem.json`、`statement.md` 和 `tests/NNN.in` / `tests/NNN.out`。只允许题目材料，参考解和生成器单独交付。
- `POST /api/v1/admin/problems/import` 用现有管理员鉴权与 CSRF 检查，复用测试数据包的路径、文件和容量校验。服务端生成内部清单，在同一事务中创建私有 v1 草稿、写入测试集和审计记录。重复编号返回 409，坏包不创建题目。导入后可编辑和审核，再通过现有流程发布。
- 后端定向 `uv run --frozen pytest -q tests/test_admin_problems.py tests/test_package_validation.py tests/test_p2_remediation.py` 为 **99 passed**。覆盖示例包实际导入、结构错误、并发同编号、权限、草稿隔离与发布。首次运行中既有的子进程退出后租约回收用例出现一次失败，定向复跑通过。Ruff、格式检查、mypy 和 API 类型生成通过。
- 前端 `pnpm test` 为 **154 passed**，`pnpm build` 通过，保留既有 Monaco 体积告警。隔离 PostgreSQL 和 Redis 上经 Playwright 实测下载示例、坏包报错、正常包创建私有草稿并打开题目详情。已部署到本机同源预览，下载和就绪探针返回 200。
- 导入校验覆盖格式和测试文件完整性。参考解、样例与测试答案的正确性由管理员在发布前审核。此批次未重跑后端全量或 Linux 发版验收。

### 题目编辑流程简化（2026-11-25）

- 题目管理列表和详情移除版本数量、版本表以及手动选版。新题和整题 ZIP 导入直接打开草稿。有草稿的已发布题也直接打开草稿，没有草稿时点「编辑题目」按当前已发布内容初始化。编辑页提供「保存草稿」以及「发布题目」或「发布更新」。
- 发布前先保存页面上的题面、样例和评测设置，保存失败则不发送发布请求。测试数据仍在上传成功后绑定到草稿，归档题只读。后台发布快照、比赛绑定、提交引用、数据库与 API 契约继续沿用原规则。
- `pnpm test` **25 文件 / 156 项通过**，`pnpm build` 含类型检查通过。隔离 PostgreSQL / Redis 上用 Playwright 走通导入草稿首发、查看时不建草稿、编辑生成或续用草稿、保存期间保留原发布内容、390 px 打开测试数据选择器，以及直接发布未单独保存的题面。发布后核对原快照和绑定的测试集。已更新本机预览。未重跑后端全量或判题联调。

### 个人中心提交日历（2026-11-25）

- `/profile` 增加最近 365 天的提交日历。颜色按当日次数分级，可悬停、点按或用方向键查看日期。390 px 默认显示最近日期，横向滑动时星期列固定。
- `GET /api/v1/users/me/activity` 按 UTC+08:00 统计本人受理的练习与比赛提交，每条只计一次，公开个人页不读取该接口。按用户与日期范围使用已有提交索引，查询结果按自然日聚合。
- PostgreSQL / Redis 隔离栈的 `tests/test_stats_rankings.py` 为 **17 passed**，覆盖午夜与区间边界、重判、不同账号和匿名访问。变更文件的 Ruff、mypy、OpenAPI 与前端类型生成通过。前端 `pnpm test` **157 passed**，`pnpm build` 通过。Playwright 在 1440 px / 390 px 验证真实 API 计数、悬停、键盘和横向滑动，已更新本机预览。

### 系统设置与 SMTP（2026-11-25）

- 「管理 → 系统设置」支持查看配置来源、设置 SMTP 服务器/端口/加密方式/发件人与凭据，以及向指定地址发送测试邮件。保存即时生效，授权码加密落库，不回显；管理员写请求经 CSRF，发送测试邮件有限流。
- Alembic `0007_smtp_settings` 新增邮件配置表，旧环境变量继续作为首次配置来源。后台配置支持公网 STARTTLS/TLS。生产 API 共用原有 `EMAIL_CODE_SECRET`；轮换后需重新保存后台邮件配置。详见 [邮件账号运维](OPERATIONS.md#9-邮件账号运维)。
- PostgreSQL / Redis 隔离栈定向测试 **17 passed**，覆盖加密持久化、凭据留空规则、即时发码、匿名和普通账号拒绝、CSRF 以及内网地址拒绝。Ruff、mypy、锁文件检查、OpenAPI 和前端类型生成通过。
- `pnpm test` **157 passed**，`pnpm build` 通过。390 px Playwright 用真实本地 SMTP 捕获器收到了测试邮件，保存配置、刷新回读及授权码不回填通过。预览已恢复并升级，仍使用原预览数据库与本地捕获器。未验正式邮箱服务商的认证与外部投递。

### 本机试用界面调整（2026-11-25）

- 系统设置输入框与下拉框统一盒模型和 44 px 高度，字段按列留白。测试邮件输入框和按钮桌面等高，手机分行。
- 账号管理将「当前账号」移至用户名旁，状态独立成列；过长的用户名和昵称收成单行，悬停可查看全文。880 px 以下同一组账号数据改为卡片布局，搜索和操作保留在可见区域。用例检查当前账号仍没有禁用按钮。
- 提交记录筛选区单起一行，手机两列排布。提交和排行榜使用正文色链接与浅下划线，悬停和键盘聚焦时换为主题绿。比赛提交与榜单共用表格样式。
- `pnpm test` **158 passed**，`pnpm build` 通过。Playwright 在 320–1440 px 多个宽度验证表单间距、行动按钮位置、长账号、当前账号标记和页面无横向溢出；管理页使用隔离前端夹具，公开提交和练习榜使用本机 API 数据。前端产物已更新至本机预览。

### 公开练习题解（2026-11-25）

- 公开练习题增加「题解」页签。切换时保留 Monaco 作答内容与正在编辑的题解，桌面继续并排展示阅读区与编辑器，手机共用题面/作答/结果的区域导航。题解正文点开后显示。
- 本人有有效练习 AC 后可发布、预览及编辑每题唯一的 Markdown 题解。匿名可读，作者与管理员可删除。无公开资格的题返回 404，隐藏禁用作者。发帖使用现有身份、CSRF 与 Markdown 清洗。迁移 `0008_problem_solutions` 已应用到本机预览。
- 后端定向 **11 passed**，Ruff、mypy、OpenAPI 与前端 API 类型生成通过。前端 **159 passed**，类型检查与构建通过。桌面与 390 px 浏览器使用 PostgreSQL 隔离数据走通按需读取、保留编辑态、发布、修改、匿名阅读和删除；有效 AC 使用测试库夹具。未重跑 Linux 沙箱全链路。

### 收藏、继续做题与试运行（2026-11-26）

- 题目页可以收藏或将同一道题加入多个自建题单。个人中心可以新建、改名、删除私有题单，查看本人通过进度并跳到下一道未通过的题。进度沿用正式练习的有效结果。迁移 `0009_study_lists` 已在隔离库及本机预览库应用。
- 个人中心从当前浏览器恢复最近的练习草稿，打开题目时恢复原语言和源码。旧草稿可读取，最新编辑时间从此次更新之后开始记录。
- 公开练习题的「试运行」支持运行公开样例或自定义输入，显示实际输出、标准错误、耗时及编译诊断。临时任务和结果由 Redis 保存，Celery Worker 使用真实 go-judge 执行。试运行不会增加正式提交、日历或榜单计数。私人做题笔记留待后续。
- 在隔离 PostgreSQL 17.6 / Redis 7.4 上执行 `uv run --frozen pytest -q tests/test_trial_runs.py tests/test_study_lists.py tests/test_problem_progress.py tests/test_judge_units.py tests_unit` 为 **91 passed**。Ruff、格式检查、mypy、OpenAPI 导出和 API 类型生成通过。前端 `pnpm test` **25 文件 / 160 项通过**，`pnpm type-check`、`pnpm build` 通过。
- 桌面和 390 px Playwright 走通收藏、同题加入两个题单、读取通过进度、旧草稿恢复、Windows go-judge v1.14.0 的 Python 样例输出 3 和自定义输入输出 42。另用同源 API 验证 C++ 自定义输出、标准错误、Python 编译错误和正式提交数不变。预览入口已更新，就绪探针 200。
- WSL 启动报 `ERROR_NO_SYSTEM_RESOURCES`，本次未完成 Linux 沙箱实测。下次 Linux 发版验证补验试运行与正式队列并行处理。

### 题面与题解页签（2026-11-26）

- 桌面阅读区改为贴着卡片上沿的文字页签，对齐正文，以细绿线标记当前项。手机继续使用四项区域导航。
- `pnpm test` 160 项通过，`pnpm build` 成功。Playwright 在同源预览验证 1440 px 的视觉、Tab 和 Enter 切换以及编辑器保留，并在 390 px 验证题面、题解和作答切换无横向溢出。预览已更新。
- 练习题标题移除重复的「题库」链接和上方留白。前端 160 项通过，生产构建成功；1440 px 和 390 px 同源预览均可从顶栏进入题库。

### 编辑器下方的试运行（2026-11-26）

- 练习题编辑器下方内联展示「运行样例」和「自定义输入」。点样例直接运行，自定义输入就地展开并保留，输出与错误显示在同一区域。
- `pnpm test` 160 项通过，`pnpm build` 成功。隔离栈经 Playwright 和真实 Windows go-judge 验证 1440 px 样例返回 3、连点只发一次、自定义输入返回 42，390 px 在「作答」内返回 54 且无横向溢出。匿名运行正确进入登录页。预览已更新。

### 统一代码运行入口（2026-11-26）

- 编辑器下方改为「输入」和「运行」。输入默认填入第一个样例，多组样例可切换。可直接修改输入，修改后可恢复所选样例。样例结果显示预期和实际输出，自定义数据显示实际输出。
- 试运行请求增加可选的 `sample_ordinal`，保留省略时运行全部样例的接口行为。更新 OpenAPI 和前端类型。后端定向 34 项、Ruff、mypy、前端 160 项和生产构建通过。
- 1440 px 和 390 px 浏览器使用真实 Windows go-judge 验证默认样例、单跑第二组、修改输入、恢复样例与连点守卫。另外验证旧请求可运行全部样例。本机预览已更新。

### 个人中心操作按钮对齐（2026-12-01）

- 普通用户和管理员个人中心的页首操作统一使用站内链接按钮。各按钮等宽等高，查看提交使用主按钮配色，窄屏自动换行。
- `pnpm exec vitest run src/views/ProfileView.spec.ts` 6 项通过，`pnpm build` 通过。本机 Chrome 实测管理员页三个按钮桌面均为 120 × 42 px，390 px 和 320 px 下均为 100 × 42 px，页面无横向溢出。

### 阿里云 ECS 私有试运行（2026-12-01）

- 基于 `db0bc82` 和本次前端镜像静态资源修复，在本机通过生产 Compose 构建 Linux amd64 镜像，经 Workbench 传输，服务器校验 SHA256 后启动独立项目 `fastapi-oj`。源码配置位于 `/opt/fastapi-oj/releases/db0bc82`，环境配置位于 `/opt/fastapi-oj/production.env`。使用独立数据卷、全新数据库和 A+B 演示题。
- Nginx 只绑定 `127.0.0.1:18573`。Celery 和 go-judge 并行度均为 1。现有 1Panel/OpenResty 和 QQ Farm 在部署后仍运行。用户后续自行配置反代和 DNS。切换到 HTTPS 时，在环境文件增加对应的 `ALLOWED_ORIGINS` 并设置 `SESSION_COOKIE_SECURE=true`。
- 维护命令在发布目录执行 `docker compose -p fastapi-oj --env-file /opt/fastapi-oj/production.env -f compose.prod.yml -f compose.ecs.yml ps`。初始管理员为 `ojadmin`，凭据保存在服务器 root 专用文件 `/opt/fastapi-oj/admin-initial.txt`。
- 部署定向测试 5 项通过。迁移退出 0，数据库在 `0009_study_lists`，就绪探针确认 PostgreSQL 与 Redis 可用，首页、题目与整题 ZIP 示例均为 200。经 Nginx 和真实 Worker 提交 A+B，Python #1、C++ #2 均为首次尝试 AC。
- 测试结束后宿主约有 599 MiB 可用内存，为短时采样。邮箱 SMTP、公开 HTTPS 和持续负载待验。
- 用户接好 HTTPS 反代后，应用仅允许 `https://oj.homeofmjr.top` 作为写操作来源，并启用 Secure 会话 Cookie。只重建了 API 容器。通过公开域名实测管理员登录 200、会话 Cookie 含 Secure / HttpOnly / SameSite=Lax、其他来源返回 403，验证会话已退出。SMTP 与持续负载仍待验。

### Java 21 判题（2026-12-01）

- Linux 判题镜像增加 OpenJDK 21，迁移 `0010_java21` 注册 `java21`。默认包 `Main` 的编译产物打成单一 JAR，供同一评测的多个测试点复用。Windows 原生模式不开放 Java。编辑器增加 Java 高亮和模板，题目及比赛继续各自配置允许语言。
- 本机 WSL2 真实沙箱验证 Java AC、WA、CE、嵌套类打包、两测试点复用与缓存清理。题库、比赛、代码运行、提交和真实沙箱定向 pytest 共 119 项通过，Ruff、格式检查、mypy、前端 160 项测试与构建通过，OpenAPI 无差异。
- ECS 更新前完成一致性备份 `20261201T104000Z`。新发布目录 `/opt/fastapi-oj/releases/java21`，应用镜像标签 `ecs-java21`，判题镜像标签 `1.14.0-java21`，判题并行仍为 1。为 A+B 发布支持 Java 的 v2，保留 v1 和已有绑定。公开 HTTPS 上 Java 样例 MATCH，正式测试提交 #3 AC 2/2，峰值约 18 MiB。Chrome 确认语言下拉框显示 Java 21、C++17、Python 3。

### 返回页面时同步登录状态（2026-12-01）

- 登录和退出成功后替换当前浏览记录。浏览器恢复缓存页面或标签页重新可见时，重新核对服务端会话。会话已退出就同步清除顶栏和旧 CSRF，受保护页回到登录页。已登录时访问登录页转到首页。
- 前端 162 项测试、类型检查及生产镜像构建通过，含恢复缓存的个人页、并发校验合并及迟到 401 保护。ECS 仅更新前端镜像至 `ecs-session-sync`，API 和 Worker 容器 ID 未变。公开 HTTPS 就绪探针通过，Chrome 实测已登录时打开登录入口会转到首页并显示账号菜单。

### 批量整题 ZIP 导入（2026-12-01）

- 导入弹窗支持点击多选和拖放，选中立即逐包上传。失败显示该文件的校验信息并继续处理其余文件。每个成功项可打开对应私有草稿，题目列表在批次结束后刷新。
- 前端 164 项测试和生产构建通过。ECS 仅切换前端镜像至 `ecs-zip-batch`。线上 Chrome 核对上传区和文件多选属性，HTTPS 就绪检查通过。批量失败与拖放行为由组件回归验证。

### 公开页面文案整理（2026-12-02）

- 练习榜、比赛榜和比赛列表去掉规则版本、缓存及服务器时间等内部信息。比赛详情在开赛前提示题目何时可查看，待评测或待复核的比赛榜仍会提示排名可能更新。个人页和评测结果使用「通过次数」「最近通过」「评测轮次」等直白标签。
- `pnpm test` 164 项、`pnpm type-check`、生产镜像构建通过。ECS 前端切换至 `ecs-public-copy`，API 和 Worker 容器 ID 未变。在线上 Chrome 核对练习排行榜、比赛列表，HTTPS 就绪探针通过。

### GitHub 源码归档

- 源码仓库为 [Aemeath233/fastapi-online-judge](https://github.com/Aemeath233/fastapi-online-judge)，可见性为私有。保留项目提交历史。
- `.gitignore` 覆盖本机 AI 助手目录、真实环境配置和本地备份。环境配置示例与隔离测试配置继续随源码维护。

### 导入草稿批量发布（2026-12-02）

- 题目管理可多选草稿、全选本页和跨页保留选择。每页可选 20、50 或 100 条。批量首次发布每次最多 100 道，可保留原可见性、全部公开或全部设为私有。失败项显示原因和题目链接。已发布题目的修订仍从详情页发布。
- `POST /admin/problems/publish-batch` 按选中的题目和草稿 ID 逐题锁定、校验并提交。发布与可见性同事务，成功后失效练习榜缓存，无数据库迁移。契约和 OpenAPI 已同步。
- 后端题库管理与比赛定向 `pytest -q tests/test_admin_problems.py tests/test_contests.py` 55 项、`pytest -q tests_unit` 51 项通过。Ruff、格式检查、mypy 通过。前端 `pnpm test` 164 项、`pnpm type-check` 和 `pnpm build` 通过。恢复 `.gitignore` 中显式生产环境文件规则，继续通过部署入口断言。
- 隔离 PostgreSQL 17 / Redis 7 + Vite preview 的 Playwright 验证覆盖 80 道题跨页勾选，79 道公开成功，1 道缺测试数据的题保留为私有草稿。390 px 视口没有页面横向溢出。
- 用户确认后，ECS 仅切换 API 和 Nginx 至 `ecs-bulk-publish`。应用入口及批量发布前端资源经 HTTPS 返回 200，匿名批量请求返回 404；PostgreSQL、Redis、Worker、Dispatcher 与判题容器 ID 核对一致。业务发布走查使用隔离库，生产草稿由管理员确认发布。
- 回退配置为服务器发布目录中的 `compose.ecs.before-bulk-publish.yml`，保留前一版 API 和前端镜像。

### RC2 全站质量调查（2026-12-02）

- 审查基线 `5bb3334`。在本机 WSL2 独立生产模式堆栈运行 PostgreSQL、Redis、Nginx HTTPS、Mailpit STARTTLS、API、Dispatcher、Worker 与 go-judge。用 Chromium 走通匿名、普通用户和管理员主路径，并在隔离库演练备份恢复。
- [代码审查](RC2_CODE_REVIEW.md) 记录 27 项。15 项实测复现、9 项静态确认、3 项待验。P1 共 11 项，包含第 51 个正式任务被恢复扫描遮挡、过期试运行迟迟停在排队、比赛状态与保存旧值、草稿和会话。
- 后端全量 374 通过 / 59 跳过，真实 Linux 沙箱/Worker 定向 31 通过。前端 164 通过，类型、Ruff、mypy、OpenAPI 与前端生成类型一致性通过。新增 `frontend/e2e/rc2_smoke.py` 和脱敏运行证据。
- [整改方案](RC2_REMEDIATION_PLAN.md) 按依赖覆盖所有问题，包含浏览器和 CI 门禁。本阶段交付调查与证据，整改等待确认。隔离环境已停止，卷保留以供复核。

### RC2 稳定性整改（2026-12-02）

- 基线 `6248ee5`。R1–R5 涵盖审查的 24 项已确认问题。具体改动与验证见 [RC2 整改验收](ACCEPTANCE_CHECKLIST.md#rc2-稳定性整改)。无数据库迁移。现有提交、题目版本、语言环境绑定及重判按原记录处理。
- 正式任务先过滤未投递或冷却中的发件箱事件，再截取恢复批次。试运行的消息与状态共享 85 秒启动截止，开始后执行截止为 90 秒，Redis 原子更新保证超时终态不会被迟到结果覆盖。
- 草稿按用户、题目 ID、语言与练习/比赛上下文隔离。旧 Slug 草稿保留，可核对后恢复。匿名草稿随本页发起的登录接续，同题同语言已有本地稿时两份均保留。确认清空后可恢复一次，存储失败时保留编辑器内容并明确提示。
- 比赛资料按服务端阶段边界与会话变更刷新，比赛榜在后台暂停、结算后停轮询。管理页只允许一个比赛写操作，未保存配置须先保存。题库筛选与页码随 URL 恢复。
- 统一请求超时、响应解析、读取消和会话代次判定。管理操作经一次 CSRF 刷新入口，批量重判同内容重试复用待确认键。测试数据绑定保留十进制字符串 ID，兼容旧整数。新增字段与参数已重新生成 OpenAPI 和前端类型。
- 隔离 WSL2 PostgreSQL 17、Redis 7。`uv run --frozen pytest -q -x --tb=short tests tests_unit` 376 passed / 59 skipped（217.32 秒），含正式任务第 51 条恢复、真实 Redis 超时终态及旧结果拒绝回写。题库 ID、试运行与恢复定向复跑 4 passed。`pnpm test` 174 passed，类型检查、生产构建、Ruff、mypy、锁文件及 OpenAPI 一致性检查通过。一次测试启动因 WSL 闲置停止导致连接超时，保持 WSL 会话后全量复跑通过。
- Chromium 经本机隔离 Nginx HTTPS、Mailpit STARTTLS、go-judge 单并行跑通 `frontend/e2e/rc2_smoke.py`。14 项通过，0 个未捕获页面异常。含草稿保存失败、登录接续、确认清空与恢复、题库返回和 200 HTML 重试、两种运行输入、正式练习 AC、比赛报名/撤销/再报名/自动开赛/AC/榜单自动刷新。[脱敏结果](rc2-evidence/remediation-browser.json)
- `OJ_REAL_JUDGE=1 uv run --frozen pytest -q -x --tb=short tests/test_judge_real.py tests/test_p5_worker.py` 31 passed（47.02 秒）。暂停隔离 Worker 后，已受理的试运行于 85.41 秒观察到失败终态，恢复 Worker 后仍为 FAILED。单并行混合样本中，正式提交在试运行期间 62 ms 受理，随后排队并于 2.28 秒观察到首轮 AC。[脱敏结果](rc2-evidence/remediation-worker.json)
- 候选签收继续跟踪同目标并发恢复（RC2-025）、实际部署拓扑的两来源代理链（RC2-027）、Windows 原生完整判题矩阵和容量复测。

### RC2 阿里云部署（2026-12-02）

- 部署源码 `577cde3`。按锁文件构建 Linux amd64 前后端镜像 `ecs-rc2-577cde3`，以 Workbench 上传压缩包并在 ECS 验证 SHA256、镜像 ID 和源码标签。备份 `20261202T051600Z` 已完成，含数据库转储与逐文件核对后的测试数据归档。
- 生产 Compose 变更经解析对比，仅更新 OJ 服务的镜像引用。API、Nginx、Dispatcher 和 Worker 实际切换至 RC2。PostgreSQL、Redis、go-judge 和判题代理的容器 ID 保留，数据库版本与新镜像 head 同为 `0010_java21`。Worker 和沙箱沿用单并行，内网入口沿用 `127.0.0.1:18573`。
- 首次切换前的字节校验发现回退配置副本多了尾随换行，原配置和运行容器仍在。按原字节重存副本后切换于 13:20:19 开始、13:22:18 完成（北京时间）。旧 Dispatcher 的退出等待拉长了切换窗口，入口期间观察到 502，切换后就绪探针恢复 200。
- 本机通过公网 HTTPS 核对 `/login`、前端 JS、就绪和 RC2 题目 ID 筛选。公网 HTML 与容器文件的 SHA256 一致。Celery 返回 `pong`，仅 1 个节点。管理员经 HTTPS 登录成功，Python 真实试运行自定义输入 `19 23` 输出 `42`，验证会话以 204 退出。
- 服务器保留原镜像与 `/opt/fastapi-oj/releases/rc2-577cde3/compose.ecs.rollback.yml`。回退只需恢复该 Compose 覆盖并重新应用 OJ 的四个运行服务。备份用于数据恢复演练或应急，应用版本回退无需覆盖数据库。

### 本机草稿和 Markdown 题面（2026-12-02）

- 练习与比赛共用本机草稿生命周期。浏览器 `localStorage` 静默保存，页面隐藏、关闭或组件卸载时同步保存待写入的编辑。去掉自动保存、自动恢复成功文案及清空草稿操作。存储失败仍提示。仅有旧稿可恢复或登录前草稿冲突时显示小按钮，恢复可撤销。
- 题管用一篇 Markdown 编辑和预览完整题面。练习、比赛与题管预览共用题面组件，`[[samples]]` 指定样例位置，省略时样例在文末。旧分栏内容兼容，保存旧格式草稿时合入 Markdown 正文。样例数据可独立复制和运行，正式评测仍用绑定测试集。
- `markdown-it` 接入 KaTeX，支持行内与独立公式，沿用 DOMPurify 清洗。整题 ZIP V1 接受只在 `statement.md` 编排所有正文的包，兼容旧字段。无数据库迁移，OpenAPI 和生成类型无变化。
- `pnpm test` 179 项通过。类型检查、冻结锁文件生产构建、Ruff、格式检查、mypy 通过。`pytest -q -x --tb=short tests/test_admin_problems.py tests/test_public_problems.py tests/test_contests.py tests/test_trial_runs.py` 62 项通过。
- 隔离 WSL2 Compose 的 `frontend/e2e/rc2_smoke.py` 15 项通过，0 个未捕获页面异常。浏览器关页重开恢复最近源码，确认界面没有成功提示或清空草稿。完整 Markdown ZIP 真实导入，题管插入样例位置并预览、保存和发布，390 px 公开题面显示行内公式与样例后提示且无横向溢出。

### 一键部署与题面版本上线（2026-12-02）

- 新增 `deploy/ecs-update.ps1` 和服务器侧 `deploy/ecs-switch.sh`。PowerShell 从指定 Git 提交构建 Linux amd64 镜像，经 Workbench 上传。服务器检查 SHA256、镜像源码、Alembic 版本和 Compose 差异，备份后先更新 Dispatcher、Worker，再更新 API 和 Nginx。就绪、Worker 和公网校验失败时触发版本回退。
- PowerShell 解析与 `bash -n` 通过。独立故障注入使新版网页切换失败，验证脚本逐字节恢复旧 Compose 覆盖并重新校验旧服务。
- 以脚本发布 `04f799e` 至 ECS，镜像标签 `ecs-04f799e`，备份 `20261202T062028Z`，14:21:27 完成。容器和公网就绪通过，Worker 回应 `pong`，数据库、Redis、go-judge 及判题代理实例保留。
- 公网 Chromium 实测「牛吃牧草」的公式显示和代码关页重开后的静默恢复。HTTPS 管理员登录通过，真实 Python 试运行输入 `19 23` 输出 `42`，验收会话已退出。
