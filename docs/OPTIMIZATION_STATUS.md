# FastAPI OJ 优化验收记录

范围：本机 checkout，按 `fastapi_online_judge_optimization_plan.md` 的四期顺序。未推送、部署或修改业务数据；没有创建迁移。

| 阶段 | 已交付 | 验收 |
| --- | --- | --- |
| 1 做题工作台 | 练习与比赛全宽；独立滚动、键盘/鼠标分栏及本地记忆；收起题面、可折叠测试/提交控制台、Monaco 快捷键与设置 | 合成题目真实 Chromium 1440 / 1920 / 390 px、拖拽及刷新记忆；前端组件回归 |
| 2 主题和反馈 | 主题跟随系统或手动选择；Monaco 可独立选配色；加载骨架与评测进度样式 | Chromium 深色刷新保持；抽查 14 对基础配色，最低浅色 5.87:1、深色 7.49:1（非全站审计） |
| 3 首页与题库 | 登录态续写、按难度统计和活动图；题库按全量结果排序、快捷标签、当前筛选随机未通过题 | 内存 SQL 4 项，覆盖排序跨页、有效练习通过率口径、过滤及匿名/用户选题 |
| 4 进度与维护 | 练习作者/管理者专用 SSE（断线和终态回普通读接口）；事务发布、租约、编译、运行和结果分类拆分；契约检查；后端补丁版本区间 | 真实 ASGI 路由 + 内存 SQL/模拟 Redis 4 项；既有判题协议及 opt-in 原生描述符模拟 9 项；Ruff、OpenAPI 和干净 Git diff |

在已装依赖上执行 `pnpm test`，30 个文件共 **201 项通过**；`pnpm build`（包含 `vue-tsc`）通过，仍有 Monaco 相关包体积告警。后端定向合计 **17 项通过**。离线执行 `uv lock --offline`、`uv lock --offline --check` 和 `uv sync --locked --offline --dry-run`；21 个直接依赖只放宽补丁区间，未提升锁中的任何包版本，未安装依赖。由应用元数据生成 OpenAPI 及 TS API 类型，通过 `backend/tools/generate_openapi.py --check`。

复查浏览器：先 `cd frontend && pnpm build`，回项目根运行 `node frontend/e2e/workspace-layout.mjs <chromium executable>`。它只打开无头 Chromium 临时配置，网页用真实构建产物，API 为独立环回合成响应，不连接业务实例。

**未实测**：专用 PostgreSQL 15432、Redis 16379 当前不可达，未启动 Docker/WSL、Celery、Linux go-judge、Java 21 或真实提交链路，未测负载吞吐。比赛保留既有轮询，SSE 不含判词、输出差异及隐藏测试数据。Linux 原生标准流保持默认关闭；`JUDGE_LINUX_NATIVE_STDIO=true` 仅在隔离 Linux 环境进行正常 C++、Python、Java 与输出边界验收后再启用。依据为 [go-judge v1.14.0 原生文件收集与缓存代码](https://github.com/criyle/go-judge/blob/v1.14.0/worker/worker.go)。旧路径可继续使用。

已有本机草稿恢复/冲突保护保持不变，未新增常驻“自动保存”文案。
