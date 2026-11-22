# 题库练习进度与通过率实施方案

代码基线为 `aa62e29`。`IMPLEMENTATION_PLAN.md` §3.1 已规划题库个人状态，§9.1 已定义题库通过率。当前 `/problems` 缺少个人状态，`accepted_count` 和 `submission_count` 仍返回零占位。本批让题库同时支持按本人进度找题和查看实际通过率，按 [A11](ACCEPTANCE_CHECKLIST.md#a11-题库练习进度与通过率) 验收。

## 1. 业务口径

| 本人练习状态 | 条件 | 页面文案 |
| --- | --- | --- |
| `solved` | 当前账号在该题有至少一条 practice 提交的有效结果为 AC | 已通过 |
| `attempted` | 有已受理的 practice 提交，当前有效结果均无 AC。包括初次待评测、CE 或 SE | 已尝试 |
| `unattempted` | 当前账号在该题没有 practice 提交 | 未开始 |

按 `problem_id` 汇总历史版本。读取 `effective_run_id`，所以重判期间继续使用旧有效结果，新有效结果发布后再改变状态。若有多条有效 AC，最后一条失效后才由已通过降为已尝试；重判失败保留的旧有效 AC 仍有效。比赛提交不计入练习进度。已登录的普通用户和管理员均可查看本人进度。

题库通过率面向所有访客，采用现有公开统计的普通启用账号资格及公开已发布练习题范围。每条 practice 提交只按当前有效 run 计一次。`accepted_count` 为有效 AC 提交数，同一用户多次有效 AC 是多条提交。`submission_count` 只计有效、已完成的用户程序评测（AC、WA、CE、TLE、MLE、OLE、RE）。初判待评测或 SE 无有效结果，分子分母均不增加。新一代待评测或 SE 时，仍按保留的旧有效结果计数。管理员、禁用账号和比赛提交排除。分母为 0 时沿用页面的 `—`。

## 2. 契约与后端

先在 `API_CONTRACT.md` §4.1、§4.2 补齐以下约定，再改后端并从真实应用重新导出 OpenAPI 与前端类型。

| 位置 | 约定 |
| --- | --- |
| `GET /api/v1/problems` | 新增可选单值 `practice_status`，接受表中的三个枚举。省略时保留原有列表与分页行为。与 `q`、`difficulty[]`、`tag[]` 取交集。 |
| 列表行 | 新增始终存在的 `my_practice_status`，类型为三种状态枚举或 `null`。匿名、预会话或失效会话在未筛选时仍可浏览，字段为 `null`。 |
| 筛选权限 | 筛选仅查询当前会话账号。匿名或预会话传合法筛选值返回 `401 AUTH_REQUIRED`，失效会话返回 `401 SESSION_EXPIRED`，非法枚举返回 `422 VALIDATION_ERROR`。 |
| HTTP 缓存 | 列表随 Cookie 变化，200 响应统一发送 `Cache-Control: private, no-store`。 |

- 复用 `get_optional_user` 等现有会话逻辑与公开题目约束。本人状态和过滤使用同一套查询条件。让状态筛选在数据库中先于 `count`、分页执行，保持按题目 ID 升序，超出末页仍返回正确 `total` 与空 `items`。
- 启用已有模型和索引。可用当前账号提交的 `EXISTS` / 聚合派生进度，并一次按当前页题目 ID 分组计算公开计数。确保带多个标签或历史 run 的题目不会重复计数。SQL 查询次数不随页内题目数增长，匿名请求只执行公共查询分支。
- 查询直接读取 PostgreSQL 事实。保持已有题库 URL、编号字符串化、列表信封、详情及比赛题面契约。优先复用现有索引，有明确查询证据时再单独说明索引迁移。

## 3. 题库页面

- 在 `ProblemsView.vue` 为登录用户增加“练习状态”列与筛选，使用三种状态文案及“全部”。匿名访客继续浏览题库和通过率。保留现有搜索、难度、标签、分页及加载/空/失败重试。提交筛选后回第 1 页；翻页和失败重试沿用已提交的筛选。标签编号从选项到请求直接保留字符串。
- 通过 `api/problems.ts` 使用生成的枚举和 DTO 类型。身份变化时立即清除上一个账号的列表状态、重置本人筛选，并重新加载。列表请求绑定当前身份和请求序号，只有最新请求可更新数据、错误和 loading。离页作废在途响应，过期会话按现有 401 处理回到公开列表。
- 根据现有 `accepted_count / submission_count` 列展示真实比例。沿用现有组件和布局，提供文字状态，颜色用于辅助辨认。

## 4. 定向验收

| 范围 | 必验 |
| --- | --- |
| 权限与分页 | 匿名列表 200 且状态字段为 null；匿名筛选 401；失效会话与非法枚举按约定处理。两个用户看到各自状态。按状态与标签/难度联合过滤时，逐页数据与 `total` 一致；私有、草稿和归档题不进入。 |
| 评测口径 | 初次待判算已尝试，多个有效 AC 保证已通过；AC 重判为 WA 后按剩余有效 AC 判定；重判失败保留旧 AC。比赛提交排除。通过率统计 CE、排除 SE/待判/比赛/管理员/禁用用户；验证同一提交多次重判只计一次。 |
| 前端 | 状态筛选回到第 1 页，后续翻页和重试保留筛选；账户切换后，迟到的旧响应无法覆盖新列表。保留失败重试和匿名浏览，用一条浏览器路径走通登录→筛已通过→翻页→退出看公开题库。 |
| 门禁 | 用隔离 PostgreSQL 跑 `test_public_problems.py`、与修改相关的 `test_stats_rankings.py` 及新增回归。更新 `docs/openapi.json`，执行 `pnpm gen:api`、相关 Vitest、`pnpm type-check` 与构建。若现有查询出现明显放大，先检查聚合范围和 SQL 执行计划。 |

验收后回填 A11 与 `IMPLEMENTATION_STATUS.md`，记录命令、结果与未验项，保留一个可回退提交。完整 E2E、压测、故障演练和 HTTPS 验证留到发版候选。

## 5. 完整执行 Prompt

```text
在 D:\Code\Python\fastapi-oj 基于 aa62e29 实现 A11「题库练习进度与通过率」。读 AGENTS.md、实施状态、基线文档和 docs/PROBLEMSET_PROGRESS_PLAN.md 第 1–4 节。保留工作区内上一轮 A10R 独立复核文档。

1. 先改 API_CONTRACT.md §4.1 / §4.2，给 GET /problems 增加可选 practice_status=solved|attempted|unattempted 和列表行必填可空 my_practice_status。未筛选仍可匿名访问。合法筛选须登录，复用现有 401 错误；非法值按 422。列表发送 Cache-Control: private, no-store。旧参数、公开题范围、排序和题面 DTO 沿用。

2. 题目状态按当前账号、problem_id 和 practice 提交计算。任何有效 AC 为 solved，有提交但无有效 AC 为 attempted，无练习提交为 unattempted。用 effective_run_id，不看正在执行的重判结果。状态过滤在总数和分页前执行，复用既有公开题与搜索筛选。当前页的 accepted_count / submission_count 批量从有效提交重算，按第 1 节排除比赛、待判、SE 和非公开统计资格账号，CE 计入总数，同一提交多代只计一次。保持查询次数不随页大小线性增长。

3. ProblemsView 复用现有 Vue、Element Plus 与 Pinia。登录后展示练习状态列和筛选，切条件回第一页，翻页、重试用已提交筛选。退出或换账号立即清除旧个人状态与筛选，丢弃旧请求的成功、失败与 finally。保留匿名题库和真实通过率，标签 ID 按字符串传递。重新导出 OpenAPI 并跑 pnpm gen:api。

4. 用第 4 节验收范围写定向回归，复用发布题目及有效 run 夹具。重点验证身份隔离、过滤前分页、重判切换与保留旧 AC、真实通过率和前端请求倒序。跑后端相关 pytest、前端相关 Vitest、类型检查和构建，以及一条登录→筛选→翻页→退出的浏览器走查。

把实跑命令、结果和未验项填入 A11 与 IMPLEMENTATION_STATUS.md，交付一个可回退提交。完整 E2E、全量回归、压测、故障演练和 HTTPS 集中到发版候选。
```

## 6. A11R 定向补修 Prompt

独立复核 `3d94f72` 时，两条并发用例复现题库响应内部不一致和迟到 401 清空新账号。既有后端定向 24 项、前端 83 项、类型检查、Ruff check 与 mypy 通过。冻结依赖下 Ruff format --check 另指出 `problems.py` 两处换行。

```text
基于 3d94f72 完成 A11R。先读 AGENTS.md、实施状态和 A11R。保留原有 API 字段、状态枚举、分页、缓存头和公开统计口径。

1. 让同一次 GET /problems 的 total、题目行、本人状态和公开计数读取一致的 PostgreSQL 快照。真实库复现：同一题的有效结果初始为 AC，GET practice_status=solved 选完行后、聚合前，用独立事务发布 WA 并提交。基线返回 total=1，但该行 my_practice_status=attempted。修复可用单条 SQL 或题库列表查询专用的一致只读快照。若使用独立事务，复用已完成的身份解析，在第一条列表 SQL 前设置隔离级别。保留查询次数上界、超出末页 total 正确、标签正常；定向回归断言并发时整份响应遵循同一快照，下一次请求读到新结果。

2. 让题库列表的 401 副作用服从与列表数据相同的请求有效性判断。真实 HTTP 客户端复现：账号 A 发带 practice_status 的请求，切换至 B 后 A 的 SESSION_EXPIRED 才到，parseResponse 早于页面代次检查触发全局处理器，导致 B 被清空。旧身份、旧请求或卸载前请求的 401 不得清空当前身份。保留当前有效请求收到 AUTH_REQUIRED/SESSION_EXPIRED 时回公开列表的行为，其他 HTTP 调用继续使用默认 401 处理。回归走实际 apiFetch / listProblems，替换网络响应，覆盖迟到的旧 401 与当前有效 401。

3. 用项目锁定 Ruff 格式化 problems.py 的两处换行。跑 uv run --frozen ruff check、ruff format --check、mypy app，以及题库/榜单相关 pytest。跑题库与 HTTP 定向 Vitest 和 pnpm type-check。更新 A11R 与实施状态，记录确定性复现与实际结果，交付一个可回退提交。完整发版验证按原计划执行。
```
