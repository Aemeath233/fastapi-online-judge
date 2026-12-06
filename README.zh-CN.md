# FastAPI OJ

[English](README.md) · 简体中文

中文在线评测网站：注册登录、题库、Monaco 在线提交、真实沙箱评测、提交详情、个人主页、练习榜、个人 ACM 比赛、比赛榜与管理后台。

技术栈：FastAPI / Python 3.12 / Pydantic 2 / SQLAlchemy 2 / Alembic / PostgreSQL 17 / Redis 7 / Celery 5 / Vue 3 + TypeScript + Vite + Element Plus + Monaco / criyle/go-judge v1.14.0 / Nginx 同源入口。

开发与部署可从本文开始。更多说明见[接口契约](docs/API_CONTRACT.md)、[运维手册](docs/OPERATIONS.md)和[整题 ZIP 导入规范](docs/PROBLEM_PACKAGE.md)。

## 1. 依赖

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| Python | 3.12 | `backend/pyproject.toml`，锁文件 `backend/uv.lock` |
| Node / pnpm | 22 / 10 | `frontend/pnpm-lock.yaml` |
| PostgreSQL | 17 | 开发/测试分别使用 `deploy/compose.dev.yml` / `compose.test.yml` |
| Redis | 7 | 缓存、限流、Celery broker/result |
| go-judge | v1.14.0 | Linux + cgroup（镜像 `deploy/judge`）；Windows 开发/验收可用官方原生 exe |
| Nginx | 1.27 | 生产同源入口 `deploy/nginx/oj.conf` |

Windows 开发机必须用 `python -m app` 启动 API（`backend/app/__main__.py` 设 SelectorEventLoop）；直接 `uvicorn app.main:app` 会因 psycopg 不支持 ProactorEventLoop 使 `ready` 返回 503。

## 2. 本地启动（开发）

```bash
# 1) 依赖：PostgreSQL 17 + Redis 7（WSL2 内 Docker Engine）
wsl -d Ubuntu -- docker compose -f deploy/compose.dev.yml up -d

# 2) 后端依赖
cd backend && uv sync --frozen

# 3) 配置（默认即可连本机 5432/6379）
cp .env.example .env

# 4) 迁移、演示题、管理员
uv run alembic upgrade head
uv run python -m app.cli seed-demo
uv run python -m app.cli init-admin        # 交互输入用户名与密码

# 5) API（Windows 用 python -m app；Linux 也可）
uv run python -m app --host 127.0.0.1 --port 8000

# 6) Dispatcher 与 Worker（两个终端）
uv run python -c "import asyncio; from app.judge.dispatcher import run_forever; asyncio.run(run_forever())"
uv run celery -A app.tasks.celery_app worker --pool=solo --loglevel=INFO

# 7) 前端（另开终端，从仓库根目录运行）
cd frontend && pnpm install --frozen-lockfile && pnpm dev   # http://127.0.0.1:5173
```

健康检查：`GET /api/v1/health/live`、`GET /api/v1/health/ready`。go-judge 未启动时 API 仍可用，提交会按基础设施重试并最终 `SE`，`/admin/judge-health` 显示不可用。

### 整题 ZIP 导入

在「管理 → 题目管理 → 导入整题 ZIP」多选或拖入 ZIP。校验通过的题目直接发布，默认公开。导入失败时，弹窗逐包指出出错的文件或字段，并在适用时给出限制和修改方法。规范包含可直接交给 AI 的提示词。 [整题 ZIP 规范 V1](docs/PROBLEM_PACKAGE.md)

图片和下载文件可以放在 `attachments/` 下，用 Markdown 在题面任意位置引用。需要自动归入多个精选题单时，从「管理 → 精选题单」复制本站的编号，在 `problem.json` 中填写 `"featured_list_ids": ["12", "34"]`。管理员也可以在题目设置里修改所属题单。用户自建题单与收藏仅本人可见。 [示例 ZIP](frontend/public/examples/problem-package-v1.zip)

### 账号管理与密码恢复

生产注册需要验证邮箱，登录仍使用用户名。已有账号可以在「设置 → 邮箱与账号找回」用当前密码绑定邮箱。绑定后可从登录页打开「忘记密码」，使用邮件验证码设置新密码。用户的邮箱只在本人设置页显示。

部署前在 `deploy/.env.prod` 配置 `EMAIL_CODE_SECRET` 和 `SMTP_*`，再按生产启动步骤迁移到 `0006_email_accounts`。本地接入 SMTP 捕获器时，可以在 `backend/.env` 显式开启 `EMAIL_ACCOUNTS_ENABLED=true`。配置、检查和故障处理见 [邮件运维](docs/OPERATIONS.md#9-邮件账号运维)。

管理员登录后打开 `/admin/users`，可按用户名搜索、分页查看角色与状态、禁用或启用账号，并发放一次性密码重置凭据。

- 禁用账号会立即撤销该账号的全部会话；重新启用后用户需要重新登录。当前管理员自己的行不显示“禁用”入口。
- 发放凭据需要确认目标账号；凭据只在当前弹窗展示一次，可主动复制后通过安全渠道转交。关闭弹窗、离开页面或管理员会话失效后凭据即清除，不写入 URL、浏览器存储或日志。
- 用户打开 `/reset-password`，粘贴凭据并设置新密码。凭据一次性使用，成功后旧密码与全部旧会话立即失效；已用、过期或无效凭据返回 422，页面可更换凭据后重试。
- 账号仍处于禁用状态时，登录返回 `ACCOUNT_DISABLED`；需先由管理员启用。
- 同等的命令行能力：`uv run python -m app.cli disable-user`、`enable-user`、`issue-reset-token`；管理员初始化使用 `init-admin`。

### 题库练习进度与通过率

登录后 `/problems` 增加“练习状态”列与筛选：`已通过`（本人有有效 AC）、`已尝试`（有练习提交但当前有效结果无 AC，含待评测与 SE）、`未开始`（无练习提交）。按 `problem_id` 汇总历史版本并读取当前有效结果，比赛提交不计入；筛选与搜索、难度、标签取交集，并在总数与分页前执行。

通过率对所有访客展示，按有效 practice 结果聚合：`accepted_count` 为 AC 提交数，`submission_count` 含 AC/WA/CE/TLE/MLE/OLE/RE；待评测、SE、比赛提交、管理员与禁用账号不计。匿名浏览时列表的 `my_practice_status` 为 `null`。

### 判题执行模式（Windows 原生 / Linux 镜像）

编译命令、工作路径、环境变量、产物名与输出收集集中在 `backend/app/judge/execution.py`，平台与 Windows 工具路径由现有 `Settings` 从 `backend/.env` 或进程环境读取（进程环境优先）。默认 `linux`：Windows Worker 连接 WSL2/Linux 沙箱无需额外配置；Windows 原生判题必须显式设置 `OJ_JUDGE_PLATFORM=windows`。

**Linux（生产与验收默认）**：使用 `deploy/judge` 构建的 `fastapi-oj-judge:1.14.0`，工作目录 `/w`，`/bin/sh` + `ulimit -f` 限制输出，`copyOutCached` 收集原始字节。编译与运行命令来自提交绑定的 `language_profiles`，历史提交重判仍使用原绑定的语言配置。

支持 C++17、Python 3 和 Java 21。升级至 `0010_java21` 并重建判题镜像后，可以在题目草稿里勾选 Java 21 再发布。比赛还需在比赛配置允许 Java 21，并绑定支持它的题目版本。Java 以默认包的 `Main` 类为入口，多类编译结果打包为一个 JAR。Windows 原生沙箱继续使用 C++17 与 Python 3。

```bash
# go-judge 与 API/Worker 同机：compose.dev.yml 已发布 5050
wsl -d Ubuntu -- docker compose -f deploy/compose.dev.yml up -d
# 默认 JUDGE_URL=http://127.0.0.1:5050、JUDGE_AUTH_TOKEN=dev-judge-token
```

**Windows 原生（本机开发/验收）**：

1. 从 [go-judge v1.14.0 release](https://github.com/criyle/go-judge/releases/tag/v1.14.0) 下载 Windows amd64 构建并解压（本次验收 exe 大小 21,793,280 B，SHA256 `3418c7eca63e26b2ce1de82e79f888311040eaeb26a72ade4fa8a8b9d30b5bd2`），然后启动：

```powershell
C:\Temp\oj_win_judge\go-judge.exe -http-addr 127.0.0.1:5055 -auth-token win-judge-token -parallelism 2
```

2. 安装 MinGW-w64（需要 `g++.exe`，本次验收为 15.2.0）。不在 `PATH` 时用 `OJ_WINDOWS_GPP` 指向完整路径；Python 默认使用 Worker 自身解释器，也可用 `OJ_WINDOWS_PYTHON` 覆盖。解释器路径可以包含空格（已用 `C:\Temp\oj judge space\...` 实测），无需 8.3 短路径。
3. 在 `backend/.env` 或进程环境中设置：

```dotenv
JUDGE_URL=http://127.0.0.1:5055
JUDGE_AUTH_TOKEN=win-judge-token
OJ_JUDGE_PLATFORM=windows
```

4. 正常启动 API、Dispatcher 与 Worker。Worker 必须在 Windows 进程内运行；平台配置会为子进程重建 `PATH`（g++ 所在目录、`System32`、`Windows`）并设置 `SystemRoot` 与 Python UTF-8 变量。

Windows 模式使用原生进程、相对文件名与 `main.exe`。运行阶段通过 `cmd.exe /d /c` 把 stdout/stderr 重定向到任务临时文件，再用 `copyOutCached` + `/file/{id}` 取回原始字节，避免 `files` 的 JSON 字符串破坏非 UTF-8 输出；不使用 `/S`，避免含空格的解释器路径引号被剥掉。`copyOutMax` 与下载后的字节长度共同映射 OLE，空输出按合法零字节处理。由于没有 cgroup/ulimit，CPU、内存和进程数依赖 go-judge 的 Windows 原生限制，隔离强度弱于 Linux 容器，只建议用于开发与本机验收。Windows 内置 C++17/Python 命令；其他语言回退数据库 `language_profiles` 配置。

### 同源预览生产构建

```bash
cd frontend
pnpm build
pnpm exec vite preview --host 127.0.0.1 --port 8080   # /api 代理到 :8000
```

`vite.config.ts` 的 `preview.proxy` 只用于本机无 Nginx 时验证生产包；生产入口仍是 Nginx。

## 3. 生产部署（Linux + Docker Engine）

### 已安装的阿里云 ECS 更新（Windows）

在已配置 Workbench 登录和 WSL Docker 的机器上，提交源码后用 PowerShell 7 执行。

```powershell
.\deploy\ecs-update.ps1 -InstanceId i-你的实例ID -Region cn-beijing -PublicOrigin https://oj.example.com
```

可通过 `OJ_ECS_INSTANCE_ID` 环境变量提供实例 ID，省略 `-PublicOrigin` 时使用 ECS 内部就绪检查。默认发布当前 Git 提交。指定 `-Revision` 时，运行的 PowerShell 脚本必须与该提交中的脚本一致。镜像、切换脚本和探针同源于 Git 快照，发布目录保留校验清单。

普通更新适用于已有 `/opt/fastapi-oj` 布局。Compose、沙箱镜像输入、挂载文件、备份入口或 Alembic 有变化时，使用下文的生产部署流程。脚本在传包、装载镜像、备份前核查可用空间。成功条件包括 API 就绪、Worker 回复和真实沙箱试运行输出 `42`。探针需要启用 Python、有一名活跃管理员和至少一份已发布的题目快照，归档题目的快照也可用于自定义输入探针。试运行数据会按 TTL 过期。

切换失败时恢复上一版镜像配置，数据库、测试数据和托管卷继续使用当前内容。从备份恢复数据应另开恢复流程，使用新库与新目录演练后切换入口。清理限于本 OJ 已验证归属的托管标签和同目标已完成备份，保留当前及上一次回退引用，每类至少留最近三份，超过 14 天才进入清理范围。

脚本构建并上传镜像，验证 SHA256、备份数据、更新现有 Compose 上的 OJ 镜像并验收。队列服务先更新，随后切换 API 与网页入口。切换后的验收失败会恢复上版镜像配置。终端会打印该次发布目录，里面保留 `deploy.log`、`backup.log` 与 `compose.ecs.rollback.yml`。数据库与沙箱沿用启动时的配置。

### 首次部署

```bash
cp deploy/.env.prod.example deploy/.env.prod   # 修改密码、JUDGE_AUTH_TOKEN、ALLOWED_ORIGINS
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod config --quiet
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod up -d --build
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod ps
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend \
  python -m app.cli init-admin
```

启动顺序（P7-R）：`migrate` 服务用同一后端镜像执行一次 `alembic upgrade head`；只有它以 0 退出，`backend` 才启动；`backend` 通过 `/api/v1/health/ready` 后，Dispatcher、Worker 与 Nginx 才开始。空卷首启与版本升级都执行同一条 `up -d --build`，**不要手工迁移**，也不要让多个服务各自迁移。

```bash
# 升级：拉取新代码后原命令重建并启动；迁移在 backend 之前自动完成
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod up -d --build
# 查看迁移与依赖门控状态
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod ps -a
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod logs migrate
```

迁移失败时：`migrate` 以非 0 退出，`backend`/Worker/Dispatcher/Nginx 保持未启动；查看 `logs migrate` 修复数据库或迁移配置，再执行 `up -d`。`up -d` 会重新创建已退出的迁移容器。管理员初始化要在 `backend` 健康后执行；已初始化过则用 `--force` 重置。

生产镜像内含 `pg_dump` / `pg_restore` / `psql`，可在 API 容器内直接执行备份恢复（备份与测试数据卷已挂载）。恢复目标放在持久卷子目录，暂存与发布在同一卷内：

```bash
# 1) 新建空恢复库（在 postgres 容器内执行）
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec postgres \
  createdb -U oj oj_restored
# 2) 恢复到新库 + 测试数据卷子目录；URL 中的密码必须 percent-encode
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend \
  python -m app.backup restore --backup-dir /data/backups/<stamp> \
  --target-database-url 'postgresql+psycopg://oj:<urlencoded-password>@postgres:5432/oj_restored' \
  --target-test-data-dir /data/testdata/restored
# 3) 在 deploy/.env.prod 切换（保持同一 Compose 文件）
#    POSTGRES_DB=oj_restored
#    TEST_DATA_DIR=/data/testdata/restored
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod \
  up -d --force-recreate migrate backend worker dispatcher
# 4) 回退：改回 POSTGRES_DB=oj、TEST_DATA_DIR=/data/testdata，再执行同一 up -d --force-recreate
```

`TEST_DATA_DIR` 是卷内路径：API/维护入口对 `/data/testdata` 读写，Worker 仍以只读方式挂载同一卷；恢复子目录对新建的 API/Worker 容器同样可见。旧库、卷根数据和旧备份不会被恢复流程覆盖。

以上切换使用 `POSTGRES_DB` 构造连接串。如果已设置显式 `DATABASE_URL`，切换时将该 URL 指向恢复库，回退时还原原 URL，并同步切换 `TEST_DATA_DIR`。

### 数据库连接配置（P7-R R6）

PostgreSQL 容器使用 `POSTGRES_PASSWORD` 原始值；应用默认由 `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_HOST` / `POSTGRES_PORT` / `POSTGRES_DB` 构造连接串，并用 SQLAlchemy `URL.create` 对用户名和密码编码，因此密码含 `@`、`%`、`/` 等字符时不需要手工转义。显式 `DATABASE_URL` 优先于这些组件，适合已有开发/外部配置；显式 URL 中的保留字符必须自行 percent-encode（例如 `p@ss%word` → `p%40ss%25word`）。Alembic 在写入配置前把 `%` 转义为 `%%`，迁移与 API/Worker/Dispatcher/备份共用同一连接配置。

### 构建上下文（P7-R R7）

`.dockerignore` 排除任意层级的 `.env`、`.env.local` 和 `.env.*`（包括 `frontend/.env.production`、`deploy/.env.prod`），同时排除依赖、缓存、构建产物、Git 元数据、测试数据与备份。`deploy/.env.prod.example` 等样例继续由 Git 跟踪，但不会被复制进生产镜像。

- `compose.prod.yml` 包含 PostgreSQL、Redis、迁移、API、Dispatcher、Worker、go-judge、Nginx（前端构建产物）。
- Nginx 的 SPA 回退前缀与 `frontend/src/router/index.ts` 保持一致（题库、提交、榜单、比赛、个人页、用户页、后台、登录注册、设置）；`/api/` 反代，其余未知路径 404。部署前用生产镜像执行 `docker run --rm fastapi-oj-frontend:${APP_TAG:-p7} nginx -t`。
- Nginx 固定为 `172.28.0.10`，API 的 `FORWARDED_ALLOW_IPS` 只信任该地址；Nginx 用 `$remote_addr` 重建 `X-Forwarded-For`。若外层还有 TLS 代理，必须让 Nginx 通过 `set_real_ip_from` / `real_ip_header` 还原真实客户端，或把该代理加入信任列表并在文档记录代理链。多项目共存时用 `COMPOSE_SUBNET`、`NGINX_IP` 与 `FORWARDED_ALLOW_IPS` 同时改到未占用子网/地址，并使用不同的 `HTTP_PORT`。
- 私有测试数据存放在 `testdata` 卷，只挂载给 API（读写）与 Worker（只读）；Nginx 配置不暴露任何测试数据路径。
- 判题容器需要 `privileged` 与 host cgroup；不满足时请勿启动 `judge` 服务，并接受提交进入重试/SE。
- HTTPS 由外层终止时设置 `SESSION_COOKIE_SECURE=true`，并把真实站点地址写入 `ALLOWED_ORIGINS`；此时应实测 Cookie 的 `Secure` 属性。
- 备份与恢复：`deploy/backup/backup.sh`、`deploy/backup/restore.sh`，详见 `docs/OPERATIONS.md` §7。

## 4. 测试

```bash
# 测试依赖（独立端口 15432/16379，避免碰业务库）
wsl -d Ubuntu -- docker compose -p fastapi-oj-test -f deploy/compose.test.yml up -d

cd backend
uv run pytest -q tests tests_unit          # 非真实沙箱用例
OJ_REAL_JUDGE=1 uv run pytest -q tests/test_judge_real.py   # Linux go-judge 真实沙箱
```

Windows 原生 go-judge（先启动 `127.0.0.1:5055`）：

```powershell
$env:OJ_WINDOWS_JUDGE="1"
$env:JUDGE_URL="http://127.0.0.1:5055"
$env:JUDGE_AUTH_TOKEN="win-judge-token"
uv run pytest -q tests/test_judge_windows.py
```

```bash
cd ../frontend
pnpm test && pnpm type-check && pnpm build
```

Windows 下若临时目录过长，请给 pytest 指定短 `--basetemp`（例如 `C:\Temp\ojtest`），避免 `WinError 206`。

## 5. 目录

```text
backend/   FastAPI、迁移、判题、测试
frontend/  Vue 3 + TS 前端
deploy/    Compose、Dockerfile、Nginx、判题镜像、备份脚本
docs/      接口契约、OpenAPI、运维与导题规范
```
