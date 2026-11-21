# FastAPI OJ

中文在线评测网站：注册登录、题库、Monaco 在线提交、真实沙箱评测、提交详情、个人主页、练习榜、个人 ACM 比赛、比赛榜与管理后台。

技术栈：FastAPI / Python 3.12 / Pydantic 2 / SQLAlchemy 2 / Alembic / PostgreSQL 17 / Redis 7 / Celery 5 / Vue 3 + TypeScript + Vite + Element Plus + Monaco / criyle/go-judge v1.14.0 / Nginx 同源入口。

接口契约见 [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md)，业务规则见 [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md)，验收见 [`docs/ACCEPTANCE_CHECKLIST.md`](docs/ACCEPTANCE_CHECKLIST.md)，运维见 [`docs/OPERATIONS.md`](docs/OPERATIONS.md)，P7 实测见 [`docs/DELIVERY_REPORT.md`](docs/DELIVERY_REPORT.md)。

## 1. 依赖

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| Python | 3.12 | `backend/pyproject.toml`，锁文件 `backend/uv.lock` |
| Node / pnpm | 22 / 10 | `frontend/pnpm-lock.yaml` |
| PostgreSQL | 17 | 开发/测试分别使用 `deploy/compose.dev.yml` / `compose.test.yml` |
| Redis | 7 | 缓存、限流、Celery broker/result |
| go-judge | v1.14.0 | Linux + cgroup；镜像 `deploy/judge` |
| Nginx | 1.27 | 生产同源入口 `deploy/nginx/oj.conf` |

Windows 开发机必须用 `python -m app` 启动 API（`backend/app/__main__.py` 设 SelectorEventLoop）；直接 `uvicorn app.main:app` 会因 psycopg 不支持 ProactorEventLoop 使 `ready` 返回 503。

## 2. 本地启动（开发）

```bash
# 1) 依赖：PostgreSQL 17 + Redis 7（WSL2 内 Docker Engine）
wsl -d Ubuntu -- bash -lc 'cd /mnt/d/Code/Python/fastapi-oj/deploy && docker compose -f compose.dev.yml up -d'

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

# 7) 前端
cd frontend && pnpm install --frozen-lockfile && pnpm dev   # http://127.0.0.1:5173
```

健康检查：`GET /api/v1/health/live`、`GET /api/v1/health/ready`。go-judge 未启动时 API 仍可用，提交会按基础设施重试并最终 `SE`，`/admin/judge-health` 显示不可用。

### 同源预览生产构建

```bash
cd frontend
pnpm build
pnpm exec vite preview --host 127.0.0.1 --port 8080   # /api 代理到 :8000
```

`vite.config.ts` 的 `preview.proxy` 只用于本机无 Nginx 时验证生产包；生产入口仍是 Nginx。

## 3. 生产部署（Linux + Docker Engine）

```bash
cp deploy/.env.prod.example deploy/.env.prod   # 修改密码、JUDGE_AUTH_TOKEN、ALLOWED_ORIGINS
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod up -d --build
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend \
  alembic upgrade head
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend \
  python -m app.cli init-admin
```

- `compose.prod.yml` 包含 PostgreSQL、Redis、API、Dispatcher、Worker、go-judge、Nginx（前端构建产物）。
- 私有测试数据存放在 `testdata` 卷，只挂载给 API（读写）与 Worker（只读）；Nginx 配置不暴露任何测试数据路径。
- 判题容器需要 `privileged` 与 host cgroup；不满足时请勿启动 `judge` 服务，并接受提交进入重试/SE。
- HTTPS 由外层终止时设置 `SESSION_COOKIE_SECURE=true`，并把真实站点地址写入 `ALLOWED_ORIGINS`。
- 备份与恢复：`deploy/backup/backup.sh`、`deploy/backup/restore.sh`，详见 `docs/OPERATIONS.md` §7。

## 4. 测试

```bash
# 测试依赖（独立端口 15432/16379，避免碰业务库）
wsl -d Ubuntu -- bash -lc 'cd /mnt/d/Code/Python/fastapi-oj/deploy && docker compose -p fastapi-oj-test -f compose.test.yml up -d'

cd backend
uv run pytest -q tests tests_unit          # 非真实沙箱用例
OJ_REAL_JUDGE=1 uv run pytest -q tests/test_judge_real.py   # 需要 go-judge

cd ../frontend
pnpm test && pnpm type-check && pnpm build
```

Windows 下若临时目录过长，请给 pytest 指定短 `--basetemp`（例如 `C:\Temp\ojtest`），避免 `WinError 206`。

## 5. 目录

```text
backend/   FastAPI、迁移、判题、测试
frontend/  Vue 3 + TS 前端
deploy/    Compose、Dockerfile、Nginx、判题镜像、备份脚本
docs/      契约、方案、验收、运维与交付报告
```
