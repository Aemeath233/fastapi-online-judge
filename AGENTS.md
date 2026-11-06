# AGENTS.md

本仓库是一个从零建设的 FastAPI 在线评测网站（中文 OJ）。执行 AI 在动手前必须先读本文与 `docs/` 下的基线文档。

## 必读文档

| 文档 | 作用 |
| --- | --- |
| `docs/IMPLEMENTATION_PLAN.md` | 实施方案基线（架构、阶段、业务规则） |
| `docs/AI_EXECUTION_PROMPTS.md` | P0–P7 各阶段任务 Prompt |
| `docs/ACCEPTANCE_CHECKLIST.md` | A0–A8 验收清单 |
| `docs/API_CONTRACT.md` | P0 定稿的接口契约（[定稿] 项不得擅自更改） |
| `docs/IMPLEMENTATION_STATUS.md` | 实施状态；每次对话先读它，阶段结束时更新它 |

## 技术基线

- 后端：Python 3.12、FastAPI、Pydantic 2、SQLAlchemy 2、Alembic、uv（锁文件 `backend/uv.lock`）。
- 数据：PostgreSQL 17、Redis 7、Celery 5，事务发件箱投递判题任务。
- 前端：Vue 3、TypeScript、Vite、Vue Router、Pinia、Element Plus、Monaco Editor、pnpm（锁文件 `frontend/pnpm-lock.yaml`）。
- 判题：独立 Worker 调用 criyle/go-judge REST API（v1.14.0），C++17 与 Python 3 固定环境。
- 部署：同源，Nginx 入口，服务端会话 Cookie + CSRF；开发依赖统一跑在 WSL2 Linux Docker Engine（不用 Docker Desktop）。

## 硬性约束

1. **契约优先**：API 路由、DTO 字段与可空性、错误码与状态码、编号字符串化、时间格式（RFC3339 UTC 毫秒 `SSS+Z`）、分页信封一律以 `docs/API_CONTRACT.md` 为准；发现契约与实现冲突时先修订契约并记录，再改代码。
2. **业务规则不可绕过**（详见 PLAN 与 CONTRACT）：提交绑定不可变题目版本与语言环境；比赛窗口用数据库时间按 `start <= t < end` 校验；`effective_run_id` 决定公开成绩；重判只有当前代与当前 attempt 能发布；练习榜对公开题有效 AC 去重；`/admin/*` 对非管理员统一 404。
3. **事务边界**：submission、judge_run、outbox 必须同事务创建；幂等靠 `(user_id, scope, idempotency_key)` 唯一键。
4. **测试替身只允许出现在测试环境**；生产路径连接真实 PostgreSQL、Redis、go-judge。
5. **锁文件必须提交**：后端 `uv lock`、前端 `pnpm install`；升级依赖需显式改版本声明后重新锁定并回归。
6. **每个阶段保留一个可回退提交**，阶段结束更新 `docs/IMPLEMENTATION_STATUS.md`（已完成、实际命令与结果、已知问题、下一步）。
7. 日志与响应不得出现密码、完整会话令牌、csrf_token、隐藏测试数据与存储路径。

## 仓库结构

```text
backend/     FastAPI 应用、迁移、测试（app/ api core models schemas services judge tasks storage）
frontend/    Vue 3 + TS 前端（src/ api components views stores router）
deploy/      Compose、Nginx、判题镜像
docs/        基线文档与实施状态
```

## 常用命令

```bash
# 后端（Windows 侧运行；数据库/Redis 走 WSL2 Docker）
cd backend && uv sync --frozen && uv run pytest

# WSL2 内容器（统一环境）
wsl -d Ubuntu -- bash -lc 'cd /mnt/d/Code/Python/fastapi-oj/deploy && docker compose -f compose.dev.yml up -d'

# 前端
cd frontend && pnpm install --frozen-lockfile && pnpm type-check && pnpm build
```

WSL 内执行用 `wsl -d Ubuntu -- bash -lc '...'`；命令含 `$()` 或循环变量时在 Windows 侧会失效，须整体放进单引号或改写为显式命令。
