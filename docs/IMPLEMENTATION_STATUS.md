# 实施状态（IMPLEMENTATION_STATUS）

本文由执行者在每个阶段结束时更新。下次对话先读取本文，再核对实际源码、git 状态与运行结果后继续。

最后更新：2026-11-06（P1 完成）。

## 当前进度

| 阶段 | 状态 | 验收依据 |
| --- | --- | --- |
| P0 规格定稿 | ✅ 完成（2026-11-06） | A0 |
| P1 基础设施与账号 | ✅ 完成（2026-11-06） | A1 |
| P2 题库与后台 | ⬜ 未开始 | A2 |
| P3 真实判题闭环 | ⬜ 未开始 | A3、A4 |
| P4 刷题体验与练习榜 | ⬜ 未开始 | A5 |
| P5 比赛 | ⬜ 未开始 | A6 |
| P6 运维管理 | ⬜ 未开始 | A7 |
| P7 联调、压测与交付 | ⬜ 未开始 | A8 |

当前阶段：**P2（题库与后台）**。P0（含修订轮）与 P1 已完成。

仓库状态：git 已 init；已存在 `AGENTS.md`、`.gitignore`、`backend/`（含 `uv.lock`）、`frontend/`（含 `pnpm-lock.yaml`、`src/api/schema.d.ts`）、`deploy/compose.dev.yml`、`docs/openapi.json`；P1 阶段已保留可回退提交。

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

注：Celery 5.7 与 redis-py 8.1.0 兼容性**已由 `uv lock` 解析 + 实际收发消息测试确认**（2026-11-06），无版本冲突。前端 `vitest`、`eslint`、`monaco-editor` 未纳入 P1 的 `package.json`（[可逆]：在 P4/P5 需要时再引入，避免 P1 过度铺开；monaco 属 P4 编辑器依赖）。前端候选表中的 `@vue/tsconfig`、`vitest`、`eslint*` 同此处理，其余固定版本均已解析锁定。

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

## 已知问题

- **前端 `pnpm build` 告警**：index chunk ~1MB（element-plus 全量引入）——后续阶段按需 `unplugin-auto-import`/手摇优化，[可逆]。
- **未纳入 P1 的依赖**（[可逆]，按需再引入）：前端 eslint、vitest、monaco-editor、@vue/tsconfig。
- WSL VM 空闲关闭问题靠 keepalive 规避（见上），未改 `wsl.conf` 级配置；如复发可考虑 `wsl --manage` 保活方案。
- 性能验收目标（A8）在硬件确定前保持清单建议值，P7 按实测记录调整。

## 下一步（P2 输入）

按 `docs/AI_EXECUTION_PROMPTS.md` 第 4 节 P2 Prompt 执行题库与后台：

1. 题目/标签/难度模型与迁移，题目版本（草稿/发布/归档）与不可变版本语义。
2. 管理端题目 CRUD（§10.1/§10.2 前置：管理路由非管理员 404、CSRF、422 校验信封）。
3. 测试包 manifest format_version=1 校验（§13：JSON Schema + 错误定位 `details.errors`）。
4. 公开题目列表/详情按可见性过滤（`PROBLEM_NOT_PUBLISHED` 404 语义）。
5. 前端题目浏览与管理界面骨架；导出 OpenAPI 并 `pnpm gen:api` 回填类型。
6. 验证 A2 清单，更新本文并保留可回退提交。
