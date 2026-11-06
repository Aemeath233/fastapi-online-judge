# P2 任务清单

执行顺序：契约修订 → 数据模型与迁移 → 版本和数据包 → API → 管理后台与题库页面 → 验收。每步完成即跑对应门禁子集；最后跑全量门禁。

## 阶段 0：契约修订（先行）
- [x] S0.1 `docs/API_CONTRACT.md` §13.4 增加 `FILE_TYPE_INVALID` 行；§10 `AdminProblemDetail` 增加 `versions: AdminVersionSummary[]` 字段（spec §0）

## 阶段 1：数据模型与迁移
- [x] S1.1 `backend/app/models/problem.py`：Tag/Problem/ProblemTag/ProblemVersion/TestSuite/TestCase/AuditLog（spec §1.1）
- [x] S1.2 迁移 `0002_problems_test_data.py`（含循环 FK 延迟约束、索引、反向 downgrade）（spec §1.2）
- [x] S1.3 `core/config.py` 增加存储与上传限制配置 + `.env.example` 追加（spec §1.3）
- [x] S1.4 测试环境验证：`alembic upgrade head` 于专用测试库通过（pytest conftest 首跑即验证）

## 阶段 2：版本和数据包
- [x] S2.1 `app/storage/__init__.py`：路径防穿越、`atomic_publish`、`read_test_file`（Worker 只读）、`gc_test_data`（spec §2.1）
- [x] S2.2 `app/services/manifest_schema.py`：§13.2 Schema 内嵌（spec §2.2）
- [x] S2.3 `app/services/test_package.py`：`PackageLimits`/`PackageError`/`validate_package` 全 14 错误码 + 流式解压 + 压缩率 + content_hash（spec §2.2）
- [x] S2.4 `app/services/markdown.py::clean_markdown`、`app/services/audit.py::record`（spec §3.2）

## 阶段 3：API
- [x] S3.1 `app/schemas/problem.py` 全部 DTO 与请求体（spec §3.1）
- [x] S3.2 `app/services/problem_service.py`：create/patch problem、create/patch/publish version、archive、tags upsert、发布校验 errors[]（spec §3.2）
- [x] S3.3 `app/api/problems.py` 公开三接口（tags/problems/problems/{slug}，统一 404 语义）（spec §3.2）
- [x] S3.4 `app/api/admin_problems.py`：§10.1 九路由 + 上传/查询套件；`main.py` 注册（spec §3.2）
- [x] S3.5 CLI：`seed-demo`（幂等真实链路）与 `gc-test-data`（spec §3.3）
- [x] S3.6 后端测试：`test_admin_problems.py`、`test_package_validation.py`、`test_public_problems.py`；conftest TRUNCATE 追加 `tags`（spec §6.1）
- [x] S3.7 后端门禁：ruff / format / mypy / pytest 全绿

## 阶段 4：管理后台与题库页面
- [x] S4.1 前端依赖 `markdown-it`、`dompurify`、`@types/markdown-it`（精确版本，锁文件更新）
- [x] S4.2 `src/api/http.ts::apiUpload` + `src/api/problems.ts` + `src/api/markdown.ts::renderMarkdown`
- [x] S4.3 公开页 `ProblemsView.vue`、`ProblemDetailView.vue`（含样例复制、404/空/错误态）
- [x] S4.4 管理页 `AdminProblemsView.vue`、`AdminProblemDetailView.vue`（编辑/上传报告/发布 errors 展示/归档）
- [x] S4.5 路由 requiresAdmin 守卫 + AppNav 题库/管理入口
- [x] S4.6 vitest `markdown.spec.ts`（XSS 清洗）
- [x] S4.7 导出 OpenAPI → `pnpm gen:api` → 前端门禁 gen:api/test/type-check/build 全绿

## 阶段 5：A2 验收
- [x] S5.1 `deploy/nginx/oj.conf` 私有数据不暴露 + nginx 容器 404 遍历验证（受阻则标待验收）
- [x] S5.2 CLI `seed-demo` 实跑（重复执行两次验证幂等）
- [x] S5.3 浏览器走查 `%TEMP%\oj_p2_walkthrough.py` 12 步全 PASS（建题→上传→发布→匿名浏览→归档→错误态）
- [x] S5.4 全量门禁复跑（后端 4 段 + 前端 4 段）
- [x] S5.5 A2 14 项逐项勾选（证据：测试名/命令/截图）
- [x] S5.6 更新 `docs/IMPLEMENTATION_STATUS.md`（P2 ✅、命令结果、契约修订记录、可逆决策、已知问题、下一步）
- [x] S5.7 创建可回退 P2 提交并报告提交号（2123442）
