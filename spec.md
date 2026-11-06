# P2 题库、数据包与管理后台 — 实施规格

基线提交 `b6c07f1`；执行 `docs/AI_EXECUTION_PROMPTS.md` §4 P2；验收 `docs/ACCEPTANCE_CHECKLIST.md` A2（14 项）。
契约优先：路由/DTO/错误码以 `docs/API_CONTRACT.md` §10、§13、§12.1–12.2、§4、§1.4–1.8 为准；本规格中列出的 2 处契约修订先行记录于 `docs/IMPLEMENTATION_STATUS.md` 再改码。

## 0. 契约修订（先改契约，记录后改码）

1. `docs/API_CONTRACT.md` §13.4 增加一行：「ZIP 内目录项冒充/设备文件等非普通条目 → `FILE_TYPE_INVALID` → 422」（原表仅覆盖符号链接）。
2. `docs/API_CONTRACT.md` §10 `AdminProblemDetail` 增加字段 `versions: AdminVersionSummary[]`（非空；详情返回全部版本摘要，列表项为空数组），以兑现 §10.1「GET /admin/problems/{id} 含所有版本摘要」。

## 1. 数据模型与迁移（后端）

### 1.1 新文件 `backend/app/models/problem.py`

| 模型 | 表 | 关键列/约束 |
| --- | --- | --- |
| `Tag` | `tags` | `id` bigint PK，`name` String(32) unique |
| `Problem` | `problems` | `id` bigint PK，`slug` String(64) unique，`title` String(120)，`difficulty` String(16)，`visibility` String(16)，`status` String(16)，`published_version_id` FK→`problem_versions.id`（可空，延迟加 FK），`created_by` FK→`users.id`，`created_at/updated_at` mixin |
| `ProblemTag` | `problem_tags` | 复合 PK `(problem_id, tag_id)`，双 FK CASCADE |
| `ProblemVersion` | `problem_versions` | `id` PK，`problem_id` FK CASCADE，`version_no` int，`status` String(16)，`statement_md/input_spec_md/output_spec_md` Text，`hint_md` Text 可空，`samples` JSONB，`limits` JSONB，`checker` String(16)，`allowed_languages` JSONB，`test_suite_id` FK→`test_suites.id` RESTRICT 可空，`change_note` String(200) 可空，`published_at` 可空，`created_at/updated_at`；unique`(problem_id, version_no)` |
| `TestSuite` | `test_suites` | `id` PK，`content_hash` String(80)，`storage_key` String(255)，`manifest` JSONB，`case_count` int，`file_count` int，`total_bytes` BigInteger，`created_by` FK users SET NULL 可空，`created_at` |
| `TestCase` | `test_cases` | `id` PK，`test_suite_id` FK CASCADE，`case_key` String(64)，`ordinal` int，`input_key/answer_key` String(255)，`input_bytes/answer_bytes` int，`input_sha256/answer_sha256` String(64)；unique`(test_suite_id, case_key)`、`(test_suite_id, ordinal)` |
| `AuditLog` | `audit_logs` | `id` PK，`actor_id` FK users SET NULL 可空，`action` String(64)，`object_type` String(32)，`object_id` String(64)，`reason` String(200) 可空，`request_id` String(26)，`summary` String(500)，`created_at`；index `created_at` |

### 1.2 新迁移 `backend/migrations/versions/0002_problems_test_data.py`

按上表建表；`problems.published_version_id` 的 FK 在 `problem_versions` 建好后用 `op.create_foreign_key` 追加（循环引用）。`downgrade` 反向删除。索引：`problems(status, visibility)`、`problem_versions(problem_id)`、`audit_logs(created_at)`、`test_suites(content_hash)`。

### 1.3 配置 `backend/app/core/config.py` 增加

```python
test_data_dir: str = "data/testdata"       # 相对 backend 工作目录；data/ 已在 .gitignore
upload_zip_max_bytes: int = 104857600      # 100 MiB
upload_total_max_bytes: int = 536870912    # 512 MiB（含头预检与流式实测）
upload_file_max_bytes: int = 16777216      # 16 MiB（单文件）
upload_max_files: int = 2000
upload_max_cases: int = 500
upload_ratio_max: int = 200                # 压缩率上限
upload_ratio_floor_bytes: int = 1048576    # 低于此值不查压缩率（避免小文件误报）
orphan_grace_hours: int = 24               # 孤立文件宽限期
```

同步追加 `backend/.env.example` 注释块。所有限制读取在函数内 `get_settings()`，测试可 monkeypatch 模块内 `get_settings`。

## 2. 版本与数据包

### 2.1 新包 `backend/app/storage/__init__.py`（私有存储 + Worker 只读接口）

- `root_dir()`、`tmp_dir()`、`content_dir(storage_key)`：均 `resolve()` 后校验位于 `test_data_dir` 内，越界抛 `AppError("NOT_FOUND", ...)`（防路径穿越）。
- `atomic_publish(extract_dir, content_hash) -> storage_key`：目标 `content/<hash>` 已存在（同内容）→ 删除临时目录复用；否则 `os.rename` 原子落位（同卷）。
- `read_test_file(storage_key, rel_path) -> bytes`：**Worker 只读访问接口**（P3 使用）——规范化后必须位于该 content 目录内，按块读并受 `upload_file_max_bytes` 上限。
- `gc_test_data(grace_hours, dry_run) -> dict`：删除超宽限期的 `tmp/` 目录；删除超宽限期且 `storage_key` 未被 `test_suites` 引用的 `content/` 目录；删除超宽限期且无 `problem_versions.test_suite_id` 引用的 `test_suites` 行（引用校验通过后才删，有历史引用的测试集与版本保留）。

### 2.2 新文件 `backend/app/services/test_package.py`（校验与摄取）

数据类 `PackageLimits.from_settings()`；异常 `PackageError(code, message, status, errors)`，`errors=[{code,message,path?}]`。

`validate_package(zip_path, extract_dir, limits) -> (report_fields, content_hash, extracted)` 流程与错误码（严格按 §13.2/§13.4 顺序）：

1. `zipfile` 打开失败 → `SCHEMA_VIOLATION` 422（附解析信息）。
2. 条目预检：普通文件计数 > `upload_max_files` → `TOO_MANY_FILES` 422；任一条目头 `file_size` > 单文件上限或全部头和 > 总量上限 → `UPLOAD_TOO_LARGE` 413。
3. 根 `manifest.json` 缺失（含仅在子目录）→ `MANIFEST_NOT_FOUND` 422。
4. manifest > 单文件上限 → `UPLOAD_TOO_LARGE` 413；JSON 语法错误 → `SCHEMA_VIOLATION` 422（附行列位置）；非对象同码。
5. `format_version` 缺失/非整数 → `SCHEMA_VIOLATION`；`!= 1` → `FORMAT_UNSUPPORTED`。
6. `cases` 缺失/非数组 → `SCHEMA_VIOLATION`；`[]` → `CASE_COUNT_ZERO`；`> 500` → `TOO_MANY_CASES`。
7. 逐 case：结构/缺字段/多字段/类型 → `SCHEMA_VIOLATION`（path=`cases[i].field`）；`id` pattern → `SCHEMA_VIOLATION`。
8. `input/answer` 路径语义校验（先于 schema，保证 §13.4 #6–8 得到 `PATH_INVALID`）：URL 解码后再查、拒绝反斜杠、盘符 `X:`、绝对路径、非 `tests/` 前缀、段为 `.`/`..`；规范化（`posixpath.normpath`）后全集查重 → `DUPLICATE_PATH`。
9. `jsonschema`（draft 2020-12，`backend/app/services/manifest_schema.py` 内嵌 §13.2 原文 Schema）对整份 manifest 兜底 → `SCHEMA_VIOLATION`。
10. 引用文件存在性/类型：符号链接（`external_attr` 高 16 位 unix mode `S_IFLNK`）→ `SYMLINK_NOT_ALLOWED`；目录项/设备等非普通条目 → `FILE_TYPE_INVALID`（契约修订 #1）；input 缺失 → `CASE_FILE_MISSING`；answer 缺失 → `CASE_ANSWER_MISSING`。
11. 流式解压被引用文件 + manifest 到 `extract_dir`（16 KiB 分块）：**实际写入字节**超单文件/总量上限 → `UPLOAD_TOO_LARGE` 413；实际字节 > `upload_ratio_floor_bytes` 且实际/压缩 > `upload_ratio_max` → `UPLOAD_TOO_LARGE` 413（ZIP 炸弹，头撒谎同样被此拦下）。
12. 未被引用的文件（含 `tests/` 下）→ `warnings=[{code:"UNREFERENCED_FILE", ...}]`，不入测试集。
13. 产出 `report`（`ValidationReport` 同构）：`ok=true`、`case_count`、`file_count`=被引用唯一文件数（不含 manifest）、`total_bytes`=实际解压写入字节（manifest+引用文件）、`content_hash`=`sha256:`+hex（对 manifest 字节与各引用文件 sha256 排序拼接后哈希）、`manifest={"format_version":1}`、`errors=[]`、`warnings`。

失败统一抛 `PackageError`；路由转成 `AppError(code, message, status, {"errors": [...]})`（422 `TEST_SUITE_INVALID` / 413 `UPLOAD_TOO_LARGE`），并在 `finally` 删除 zip 临时文件与 extract 目录（**上传失败清理临时目录**）。

### 2.3 上传事务顺序（`app/api/admin_problems.py::upload_test_suite`）

按 §5.2：流式落临时 zip（边写边计数，超 `upload_zip_max_bytes` 即 413）→ `validate_package` → `storage.content_publish` → **同事务**插 `test_suites`+`test_cases` → commit → 201 `{"test_suite_id": str, "report": report}`。DB 失败时 content 目录已落位 → 由宽限期 GC 回收（**事务失败后的孤立文件可回收**）。`test_suite_id` 不透明，不回传 `storage_key`。

## 3. API

### 3.1 新文件 `backend/app/schemas/problem.py`

DTO 全按契约：`Tag`、`Sample`（`ordinal` 服务端按数组序 1..n 赋值；请求侧 ordinal 可省略）、`Limits`（默认 1000/3000/268435456/4194304）、`ProblemListItem`（`accepted_count/submission_count` P2 恒 0，注释标注 P3/P4 接真实口径）、`ProblemDetail`+`ContextInfo`、`AdminProblemDetail`（含修订 #2 `versions`）、`AdminVersionSummary`、`AdminVersionDetail`、`ValidationReport`；请求体 `CreateProblemRequest`、`UpdateProblemRequest`、`CreateVersionRequest`、`UpdateVersionRequest`。全部 bigint 用 `BigId`、时间用 `UTCDateTime`。

### 3.2 服务

- `backend/app/services/markdown.py::clean_markdown(text)`：`bleach.clean`（allowlist：p/br/hr/strong/em/del/code/pre/blockquote/ul/ol/li/h1–h6/a/img/table/thead/tbody/tr/th/td；`a[href,title]`、`img[src,alt,title]`；协议 http/https/mailto，img 仅 http/https；strip=True）+ 正则中和 markdown 链接目标里的 `javascript:/vbscript:/data:`（`](` 后可空白，大小写不敏感 → `](#`）。对 4 个 md 字段在 **写入时**执行。
- `backend/app/services/audit.py::record(db, *, actor_id, action, object_type, object_id, reason, request_id, summary)`：同事务插 `audit_logs`。
- `backend/app/services/problem_service.py`：
  - `create_problem`：事务内建 problem + 首个空模板 draft（version_no=1）+ upsert tags（按名称，小写归一去重）→ audit。
  - `patch_problem`（仅题目级 title/slug/difficulty/visibility/tags；**status 不可 PATCH**）→ audit。
  - `create_version`：已有 draft → 409 `DRAFT_ALREADY_EXISTS`；克隆当前发布版本（无则空模板），`version_no=max+1` → audit。
  - `patch_version`：仅 `status=draft` 否则 409 `VERSION_NOT_DRAFT`；写入前清洗 md、校验 samples/limits/checker/allowed_languages（字段错误 → 422 `VALIDATION_ERROR` `details.fields`）→ audit。
  - `publish_version`：校验 `test_suite_id` 非空且存在（`TEST_SUITE_REQUIRED`/`TEST_SUITE_NOT_FOUND`）、`case_count>=1`（`TEST_CASES_EMPTY`）、`allowed_languages ⊆ {cpp17,python3}` 且非空（`LANGUAGE_UNAVAILABLE`）、limits 四值在界内（`LIMIT_OUT_OF_RANGE`：cpu/wall 100–60000ms、memory 1MiB–1GiB、output 1KiB–64MiB）、statement 非空（`STATEMENT_EMPTY`）；任一失败 → 422 `VALIDATION_ERROR`，`details.errors=[{code,message,path?}]`（§10.1）。成功：置 `published_at`、`problem.status→published`、`problem.published_version_id` 切换 → audit。
  - `archive_problem`：`status=archived`（幂等 204），历史引用保留 → audit。
- `backend/app/api/problems.py`（公开）：
  - `GET /tags` → `{"items":[Tag]}`。
  - `GET /problems`（`page,page_size∈[1,100],q,difficulty[],tag[]` 重复参数）→ `Page[ProblemListItem]`；过滤 `visibility=public AND status=published AND published_version_id IS NOT NULL`；`q` 匹配 title/slug LIKE。
  - `GET /problems/{slug}` → `ProblemDetail`；非 public+published 或不存在 → **404 `PROBLEM_NOT_PUBLISHED`**（统一码，不泄露存在性；`NOT_FOUND` 保留给无该路由语义的场景）。
- `backend/app/api/admin_problems.py`（挂 `admin_write_guard`，前缀 `/admin`，非管理员 404 天然继承）：§10.1 全部 9 条路由 + §10.2 `POST /admin/problems/{id}/test-suites`（multipart `file`）、`GET /admin/test-suites/{id}` → 200 `ValidationReport`（由存储列重组）。slug 唯一冲突 → 422 `VALIDATION_ERROR`（`details.fields`，不新增错误码）。
- `main.py` 注册两个新 router（problems 用 `Depends(csrf_protect)` 组即可——仅 GET，admin_problems 用 `Depends(admin_write_guard)`）。

### 3.3 CLI `backend/app/cli.py` 追加

- `seed-demo`：**可重复导入**——按 slug `a-plus-b` 幂等：不存在则建题+标签（`模拟`/`入门`）+题面/样例；存在则更新题目级字段并确保存在发布版本。数据包由内置 §13.3 样例 1（两测试点 A+B）现写成 zip；经 `validate_package`→`content_publish` 真实链路入库，绑定 draft 后 publish。输出 problem_id/版本/套件 id。
- `gc-test-data [--grace-hours N] [--dry-run]`：调 `storage.gc_test_data`，输出回收计数。

## 4. 前端

### 4.1 依赖（`pnpm add` 精确版本，锁文件更新）

`markdown-it`、`dompurify`（运行时），`@types/markdown-it`（dev）。新增 `src/api/markdown.ts::renderMarkdown(md): string`：markdown-it 渲染 → `DOMPurify.sanitize`（默认策略剥离 `javascript:` href/onerror/script）→ HTML。

### 4.2 新增/修改文件

| 文件 | 内容 |
| --- | --- |
| `src/api/http.ts` | 追加 `apiUpload(path, formData, csrf)`：不设 Content-Type（浏览器带 boundary），带 `X-CSRF-Token`、`credentials: include`，复用 `ApiError` 信封解析 |
| `src/api/problems.ts` | 公开+管理 API 封装（类型优先取自 `schema.d.ts`） |
| `src/views/ProblemsView.vue` | 题库：搜索框、难度下拉、标签多选、`el-table`（id/slug/标题/难度/标签/通过率）、分页；loading/空/错误（可重试）三态 |
| `src/views/ProblemDetailView.vue` | 题面：标题/难度/标签/限制/语言（`cpp17→C++17`、`python3→Python 3` 标签映射，`/languages` 按契约 §11 留待 P3）、`renderMarkdown` 题面三段+提示、样例卡片带「复制输入/输出」按钮；未发布/私有/不存在 → 404 错误态 |
| `src/views/admin/AdminProblemsView.vue` | 管理列表（状态/可见性筛选）+ 新建对话框（title/slug/difficulty/visibility/tags） |
| `src/views/admin/AdminProblemDetailView.vue` | 题目级字段编辑；版本列表；新建版本；草稿编辑器（题面三段/提示/样例增删排序/limits/checker/语言多选/变更说明）；数据包上传（文件选择→报告面板：errors 红、warnings 黄、case_count 等）；发布按钮（422 `details.errors` 就地展示）；已发布版本只读；归档按钮 |
| `src/router/index.ts` | `/problems`、`/problems/:slug`、`/admin/problems`（meta requiresAuth+requiresAdmin）、`/admin/problems/:id`；守卫新增 `requiresAdmin` → 非管理员回首页 |
| `src/components/AppNav.vue` | 「题库」全员可见；「管理」仅 `store.isAdmin` |

### 4.3 前端 vitest

`src/api/markdown.spec.ts`：`<script>`、`<img onerror>`、`[x](javascript:...)`、危险 `data:` 链接渲染后全部被剥离；正常标题/列表/代码块保留。

## 5. 部署与私有数据

- `deploy/nginx/oj.conf`（新建，P7 复用）：仅 `/api/` 反代 + `/` 静态回退；**不挂载** `test_data_dir`，注释明确私有测试数据卷不进入任何 `alias/root`。
- A2 该项验证：起 `nginx:alpine` 容器加载该 conf，`curl` 断言 `/../data/testdata/manifest.json`、`/static/../../etc/passwd`、`/%2e%2e/` 均 404 且响应无文件系统信息；应用侧同时断言无任何路由暴露 `storage_key`/测试数据文件。

## 6. 测试与验收

### 6.1 后端 pytest（真实专用测试库 15432，沿用 conftest）

- `tests/test_admin_problems.py`：管理员建题（201，首个 draft）；非管理员/匿名全路由 404（参数化覆盖新增 `/admin/problems*`、`/admin/versions*`、`/admin/test-suites*`）；缺 CSRF 403；slug 冲突 422；`POST versions` 已有 draft→409、发布后新建→克隆内容；`PATCH version` 已发布→409 `VERSION_NOT_DRAFT`；发布无套件/空套件/语言不可用/limits 越界 → 422 `details.errors` 含对应 code；上传成功 201 报告断言；绑定→publish 200→问题 `status=published`、`published_version_id` 切换；**发布后版本不可变**（PATCH→409）；二次 publish→409；归档→204 且公开列表/详情 404；公开列表过滤 private/draft/archived；搜索/难度/标签筛选、分页、空列表、`page_size=101`→422；md 清洗（`<script>`/`onerror`/`javascript:` 均不出现）；审计行存在。
- `tests/test_package_validation.py`（对应 §13.4 全 14 项 + A2 安全项）：format_version=2、缺 cases、`cases:[]`、重复 id、input/answer 文件缺失、`../`、绝对路径、盘符、反斜杠、符号链接条目（手工构造 `external_attr`）、目录项冒充（`FILE_TYPE_INVALID`）、规范化重复路径、manifest 不在根、501 cases、2001 files、zip 超限（monkeypatch 小 limits 测流式 413）、实际解压超限、压缩率炸弹（8 MiB 全零）→ 413；JSON 语法错误含位置；**失败后 `tmp/` 无残留**；上传成功→DB 注入失败（monkeypatch commit 抛错）→ content 目录残留→ `gc_test_data(grace=0)` 回收；有版本引用的套件 GC 保留；`read_test_file` 越界路径拒绝。
- `tests/test_public_problems.py`：公开三接口契约形状、`PROBLEM_NOT_PUBLISHED` 404 统一性（存在与不存在 slug 同码）。
- `conftest.py`：`TRUNCATE` 列表追加 `tags`（无 users FK，需显式清理；其余表经 CASCADE 覆盖）。

### 6.2 门禁（与 P1 相同，全部通过才算完成）

```bash
cd backend && uv run --frozen ruff check . && uv run ruff format --check . \
  && uv run mypy app && uv run python -u -m pytest -q
cd frontend && pnpm gen:api && pnpm test && pnpm type-check && pnpm build
# OpenAPI 导出（STATUS 已记录命令）→ docs/openapi.json → pnpm gen:api 无意外 diff
```

### 6.3 浏览器真实闭环（A2 核心）

新脚本 `%TEMP%\oj_p2_walkthrough.py`（Playwright headless，截图 `%TEMP%\oj_p2_walk`）：
1. 管理员登录 → 2. 新建题目 → 3. 新建/编辑草稿（含危险 md 样本）→ 4. 上传 A+B 样例 zip → 断言报告 `ok/case_count=2` → 5. 发布 → 6. 退出 → 7. 匿名访问 `/problems` 搜到题目 → 8. 打开详情：断言题面渲染、无 `script`/`onerror`、`javascript:` 链接被中和、样例复制可用 → 9. 私有题目详情 404 态 → 10. 管理端只读发布版本 → 11. 归档后公开列表消失 → 12. 错误态（上传坏包展示错误定位）。
前置：dev 栈（compose.dev.yml 5432/6379，已在运行）+ `uv run python -m app --port 8000` + `pnpm dev`（5173）+ `init-admin`。
交付：12/12 PASS 记录 + 截图目录。

### 6.4 A2 勾选与状态回填

- 14 项 A2 逐项勾选，证据引用测试名/命令/截图。
- `docs/IMPLEMENTATION_STATUS.md`：进度表 P2 ✅、P2 交付章节（实际命令与结果、契约修订 2 条记录、可逆决策：slug 标签/文件名模式、tags 按名 upsert、`PROBLEM_NOT_PUBLISHED` 统一 404、`/languages` 留 P3、ratio 上限与宽限期默认值、`accepted_count` 恒 0 至 P3/P4）、已知问题、下一步 P3。
- Nginx 项若容器验证受阻 → 按清单规则标「待验收」并写复现命令。

## 7. 交付物

1. 单个可回退提交（P2）：全部后端/前端/部署/文档变更。
2. 对话交付：提交号、门禁命令与结果、浏览器走查 12 步结果、A2 勾选说明、STATUS 更新说明。

## 8. 明确不做（防蔓延）

- 不实现提交/判题/统计真实口径（P3/P4；`accepted_count/submission_count` 返回 0）。
- 不实现 `GET /languages`、重判、比赛、榜单（§11 保留）。
- 不做数据包编辑/删除接口（P2 仅上传+查询+GC）。
- 不引入对象存储、分片上传、断点续传。
