# P7-R 生产入口补修与 A8 目标环境复验

代码基线为 `1f43f55`，父提交为 `b88e50e`。本轮修复四处生产部署问题，补齐 [A8.4](ACCEPTANCE_CHECKLIST.md#a84-p7-r-生产入口与目标环境复验) 的目标环境证据。

## 1. 独立复核证据

在 Windows 使用隔离 PostgreSQL 17.6、Redis 7.4，提交、比赛、榜单定向 **69 项**、后端纯逻辑 **33 项**、前端 **56 项**通过。Ruff、格式检查、mypy、前端类型检查和生产包构建通过。WSL2 两次因宿主资源不足启动失败，原生 Nginx 启动命令被本地执行策略拦截。后端全量沿用交付方记录。

| 编号 | 证据 | 影响 |
| --- | --- | --- |
| R1 | 用 Vue Router 路由逐项对照 `deploy/nginx/oj.conf`，11 条路由缺少 SPA 回退 | 直接打开或刷新比赛、提交、榜单和个人页面返回 404 |
| R2 | 真实空库上 `/api/v1/health/ready` 为 200，`/api/v1/problems` 为 500。部署说明先整栈启动再迁移 | 迁移完成前入口已可能接流量，Dispatcher 与 Worker 也可能提前访问业务表 |
| R3 | Uvicorn 使用 `forwarded_allow_ips=""`，中间件探针收到两个不同客户端地址后，交给应用的是同一个代理地址 | Nginx 后的用户共用登录、注册 IP 配额 |
| R4 | `git check-ignore --no-index deploy/.env.prod` 返回 1。Docker 构建根缺少 `.dockerignore`，前端 Dockerfile 整目录复制 | 实际生产配置会出现在 Git 可提交路径中，本机依赖和环境文件也会进入构建上下文 |

本地 Vite 联调、备份恢复、队列重投与读压保留为已实测记录。A8 原提交压测的 `600 × 202` 是已报告的响应数，20 个账号在 30 秒内受理 600 个新提交，与默认 2 秒间隔不相容。实际生效配置及新增行数需要复核。100 并发读取的现有结果为 p95 `929.6 ms`，建议目标为 `500 ms`。

## 2. 四项补修

### R1 同源入口的 SPA 路由

核对 `frontend/src/router/index.ts` 与 `deploy/nginx/oj.conf`。补齐 `/contests`、`/submissions`、`/rankings`、`/profile`、`/users` 及其合法子路由。保留实际静态资源、`/api/` 反代和未知路径 404 的分流规则。

用生产镜像运行 `nginx -t`。在同源入口直接打开和刷新列表、详情、比赛榜、比赛提交详情、个人页，并检查前端路由、真实 API 请求和权限提示。核对已发布静态资源 200、未登记路径和缺失资源 404、私有测试数据没有公开路由。Vite 预览可用于前端回归，Nginx 项以真实 Nginx 证据回填。

### R2 迁移完成后放行入口

在生产 Compose 安排一次迁移，迁移与 API、Worker、Dispatcher 使用同一版本和目标库。可用独立迁移服务执行 `alembic upgrade head`，以 `service_completed_successfully` 门控依赖服务，Nginx 再等待 API 健康。保持单一迁移入口，并在 README 更新从零启动、升级、管理员初始化和迁移失败后的重试步骤。 [Docker Compose 启动顺序](https://docs.docker.com/compose/how-tos/startup-order/)

验证三种情形。空卷从零启动到 `head` 后，同源题库 API 已可用。故意使迁移失败时，业务入口等待迁移修复，Dispatcher 和 Worker 不会处理任务。用隔离旧库演练升级和重启，核对业务数据及已有待判任务，记录迁移版本、依赖状态和结果。

### R3 生产代理信任与 IP 限流

让 API 启动入口可配置可信代理来源。开发直连继续忽略转发头，生产配置把信任限制到 Nginx 或只承载可信入口的私有代理网段。Nginx 用观测到的客户端地址重建转发头。若验收环境有外层 TLS 代理，在说明中记录真实代理链和信任范围。

用两个独立来源经 Nginx 调用真实 API，在 Redis 上或通过实际额度证明注册与登录的 IP 计数分开。用同一来源触发 429 并核对 `Retry-After`。同时验证客户端自带转发头不会影响应用使用的实际地址；测试入口和依赖保持在隔离网络。

### R4 生产凭据与构建上下文

让 `deploy/.env.prod` 受到 Git 忽略规则保护，保留可追踪的 `deploy/.env.prod.example`。在生产构建使用的上下文排除真实环境文件、开发依赖和缓存、构建产物、Git 元数据及测试数据/备份。生产镜像按锁文件安装依赖，前端复制范围按实际构建所需文件收紧。 [Docker 构建上下文](https://docs.docker.com/build/concepts/context/)

核验 `git check-ignore -v --no-index deploy/.env.prod`，检查实际构建规则，并在已有本地 `node_modules` 的工作区构建一次，确认依赖来自镜像内安装。用占位凭据验收，报告仅保留 Compose 校验结果和非敏感镜像信息。

## 3. 目标环境验收顺序

1. 在独立 Linux 或可用的 WSL2 Linux Docker 环境，用专用 Compose 项目、空数据卷和隔离测试账号启动。按 README 实际执行 `docker compose config --quiet`、构建和启动，记录命令、服务状态、Linux/cgroup、软件版本和镜像标识。检查 R1–R4 后再压测。
2. 通过 Nginx 做真实浏览器闭环。普通用户登录、练习 AC、比赛报名与提交、详情和比赛榜。管理员建题、上传、发布、查看 `/admin/ops` 与重判，并等到新 generation 的有效结果。核对登录 Cookie、CSRF、私有题/源码及越权边界，HTTPS 时实测 `Secure`。
3. 在隔离的集成环境复跑 `OJ_REAL_JUDGE=1` 条件用例，包括 `tests/test_judge_real.py` 和真实 Worker 用例。走一遍 API → Dispatcher → Celery → Worker → go-judge → 有效结果；用预期 AC 提交验证 Worker 重启、broker 恢复后的最终结论。复跑恢复到新环境、榜单重建和历史提交重判，并记录实际结果与耗时。
4. 后端复跑提交、比赛、榜单定向及全量，执行 Ruff、格式检查和 mypy。前端执行 Vitest、类型检查和生产构建。通过项附命令、结果和跳过原因。

环境受阻时，继续完成可独立执行的修订和回归，在交付报告保留实测范围与具体阻断。真实 Nginx、生产镜像、Linux 判题和目标机压测按各自证据回填。

## 4. A8 压测复验

- **受理与业务写入**。按 A8 做 20 次/秒 × 30 秒。记录账号数、两次请求间隔、每分钟额度、待判上限、Redis 状态、Worker 是否运行和实际改过的配置。使用每次独立的幂等键，核对 202 数与新增 submission、初代 run、outbox 数。若专测默认限额且暂停 Worker，120 个账号各 5 次、每轮间隔 6 秒是一种分配方式。另记 429 与 5xx。
- **读取与连接池**。按原数据规模复测 50/100 并发认证混合读取，记录各阶段 p50/p95/p99、吞吐、错误及池等待。确认生产配置传入 `DB_POOL_SIZE`、`DB_MAX_OVERFLOW`、`DB_POOL_TIMEOUT_SECONDS` 的实际值。若调整 API 进程数，记录每进程的连接预算和 PostgreSQL 实际连接数。以 `500 ms` 为已有建议目标，超过时如实标注容量限制。
- **真实判题与积压**。轻量题和较重题分别记录排队延迟、执行耗时、吞吐、结果分布和 SE。持续判题同时读榜单，观察连接池与锁等待。单独测超载限流、缓存失效重建和恢复到正常延迟的时间。将受理阶段与真实判题阶段的指标分别写入报告。

## 5. 交付

更新 `README.md`、生产配置样例、`docs/DELIVERY_REPORT.md`、A8 和 `docs/IMPLEMENTATION_STATUS.md`。保留 Windows/Vite 历史结果并注明环境，把本轮目标环境结果附在相应条目。保留一个基于 `1f43f55` 的可回退提交，汇报本轮证据、阻断和工作区状态，等待独立验收。

## 6. 完整执行 Prompt

```text
在 D:\Code\Python\fastapi-oj 执行 P7-R，代码基线 1f43f55。先读 AGENTS.md 和仓库基线文档，再读 docs/P7_REMEDIATION_PLAN.md 第 1–5 节及 A8。保留已有规划文档改动。范围为四项生产入口补修和 A8 目标环境复验。

R1 修 Nginx SPA 回退。按 Vue Router 补齐 contests、submissions、rankings、profile、users 等路由，保留 API、静态资源和未知路径分流。在真实 Nginx 验证直接打开、刷新、未知路径 404 和 API 同源。

R2 修生产启动顺序。先用同版本后端镜像完成一次 Alembic 迁移，再放行 API、Dispatcher、Worker 和 Nginx。更新 README。验空库启动、迁移失败阻断、旧库升级与重启后的数据/任务保留。

R3 配置受信代理。生产仅信任已确定的 Nginx 来源，开发直连继续忽略转发头，Nginx 重建客户端地址。两来源通过真实入口用各自 IP 配额，同来源超过配额返回 429，客户端自带转发头不能改写限流身份。

R4 修 Git 与构建上下文。忽略 deploy/.env.prod，保留样例；排除环境文件、node_modules、开发产物、Git 元数据及数据卷/备份文件。以已有本地依赖的工作区做镜像构建，核对依赖来自镜像内的锁文件安装。日志和报告使用脱敏的配置或占位数据。

补 A8 目标环境证据。使用隔离 Linux + Docker/cgroup + PostgreSQL 17/Redis 7 与真实 go-judge v1.14.0。按 README 从空卷启动并记录镜像标识。通过 Nginx 做浏览器真实 AC、比赛、管理上传发布、重判与权限走查。分别跑真实沙箱、Worker 恢复、备份恢复和榜单重建。

复测 50/100 并发读取和 20 次/秒 × 30 秒受理。记录实际限流、连接池和并发配置，用独立幂等键核对受理响应与新增三表行数。分别报告 API 延迟、判题队列等待、吞吐及真实 SE；补持续判题查榜与超载恢复。100 并发未达建议目标时写明实测容量。

复跑相关回归、后端全量、前端检查和静态门禁。若目标环境受阻，执行能完成的部分，保留对应待验项和具体阻断。更新 README、DELIVERY_REPORT.md、A8 和 IMPLEMENTATION_STATUS.md，保留一个可回退提交，汇报命令、结果、未验项与工作区状态。提交后等待独立验收。
```
