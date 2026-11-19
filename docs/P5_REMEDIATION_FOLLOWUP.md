# P5-R 收尾补修方案与执行 Prompt

基线为 `adae713`，父提交为 `b625864`。本轮处理独立复核确认的剩余问题，按 A6R.7 和仍待验的 A6R 条目交付。完整 Prompt 在第 7 节。

## 1. 复核基线与修订顺序

| 项目 | 基线行为 | 主要入口 |
| --- | --- | --- |
| 个人待判计数 | 同题两条待判时，全榜为 2，个人为 1。CE、SE 与首 AC 的罚时已算对 | `backend/app/services/contest_standings.py` |
| Dispatcher 终态 SE | 最后一次尝试的租约过期，恢复扫描提交 `LEASE_EXHAUSTED` 后未刷新比赛榜 | `backend/app/judge/dispatcher.py` |
| 跨比赛幂等冲突 | 同账号跨两场有权访问的比赛复用同键，返回 `NOT_FOUND`，契约要求 `409 IDEMPOTENCY_KEY_CONFLICT` | `backend/app/services/contest_service.py` |
| 回归测试 | `_counts()` 在执行业务断言前抛出 `TypeError`。重试夹具使 Worker 跳过运行。取消测试没有经过重放路径 | `backend/tests/test_p5_remediation.py` |
| Worker 验收缺证据 | 已写两条 Redis 探针任务。仍需证实同一 Worker 能连续处理两条真实 `oj.judge_run` 并刷新榜单 | `backend/tests/test_p5_worker.py` |

前一轮独立复跑通过前端 56 项、前端类型检查和构建、后端 Ruff／格式检查／mypy，实际生成的 OpenAPI 与仓库文件一致。目标 WSL2 栈在创建 VM 时返回 `ERROR_NO_SYSTEM_RESOURCES`。这是独立复核时观察到的错误。前一位执行者的启动拦截和临时回退栈结果保留在实施状态中。

先修第 5 节的测试夹具，再逐项修第 2–4 节的业务问题。每项记录基线错误和修后结果。继续使用现有数据模型、数据库时间、行锁顺序、评测代次和 Redis 版本化缓存。

## 2. 个人待判按正式提交计数

在 `compute_entries` 对每条正式提交遍历时，以 current run 是否终态计入个人 `pending_count`。每题的 `pending` 布尔值继续用于题目状态。全榜 `pending_count` 仍按符合当前契约口径的正式提交计数。

验收输入与预期如下。

| 输入 | 预期 |
| --- | --- |
| A 在 +60s 首次有效 AC。随后有 1 次 CE、1 次 SE、同题 2 次待判 | 个人 pending=2、CE=1、SE=1。全榜 pending=2、未确认 SE=1。A=solved，罚时仍为 60s |
| B 尚未通过，已有 1 次 WA 和同题 2 次待判 | B=pending、罚时 0、wrong_count=1、个人 pending=2 |
| 保有旧有效 AC 的提交进入重判 | 仍贡献原解题与罚时，另计 1 次待判 |
| 确认上例的 SE | 原 SE 计数保留，未确认数减少 |

复用 `test_counts_after_first_ac`、`test_unsolved_wrong_count_and_pending` 与既有重判回归。保留正确的 CE/SE、首次有效 AC 和竞赛排名断言。

## 3. Dispatcher 租约耗尽后刷新比赛榜

在 `recover_once` 内保留 submission → run 的锁序与锁后复核。当前 run 确认租约超时、已达最大尝试次数时，按现有路径写入 `FINISHED/SE/LEASE_EXHAUSTED`，并收集受影响的比赛 ID。同一事务提交成功后，按比赛去重推进缓存代次。可以复用现有 `invalidate_contest_standings`。判断结果发布资格与是否需要失效时，使用锁后刷新得到的实体。

保留旧 `effective_run_id`。普通回队、已失权的旧 run、重复扫描无更新、事务失败后均保持原代次。Redis 失效失败按现有降级逻辑记录，已提交的 SE 继续作为数据库事实。

用隔离 PostgreSQL 和 Redis 预热榜单。制造仍是当前目标、最后一次尝试且租约已经过期的正式提交。也覆盖在重判前已有有效 AC 的情况。执行真实 `recover_once` 后验证：

1. run 已写入终态 SE，错误码为 `LEASE_EXHAUSTED`，旧有效 AC 保留。
2. 能读到下一代缓存。榜单立即从有待判变为待判减少、未确认 SE 增加，分数保持对应的 effective 口径。
3. 重复扫描无新写入，代次保持不变。回归普通租约恢复回队，以及 Worker 内部基础设施重试耗尽两个不同入口。

## 4. 幂等冲突和原结果授权

相同 key 在同一用户和 `submit.contest` 作用域内唯一。不同比赛属于不同请求哈希。对当前目标比赛具备访问资格的请求，哈希冲突应在读取原提交之前结束，并返回 `409 IDEMPOTENCY_KEY_CONFLICT`。响应只给冲突信息。

实际返回原 202 时，才根据匹配的旧记录验证历史提交归属、比赛关联和当前可读性。对应逻辑在初查、取得并发保护后的复查、写入冲突回滚后三个命中入口语义一致。保留当前路由的会话与 CSRF 守卫、草稿 404、取消 409 和普通截止后重放原结果的规则。发生事务回滚时，应使用稳定标量 ID 或显式重读对象，避免继续依赖已过期的 ORM 属性。

| 场景 | 预期 |
| --- | --- |
| 两场已发布且请求者均有访问权限。同账号、同 key、不同比赛 | 409 `IDEMPOTENCY_KEY_CONFLICT`，响应无旧提交信息 |
| 同一场比赛、同账号和 key，修改合法请求内容 | 同一 409，比赛授权仍适用 |
| 同一场比赛正常截止后，原账号有权读取，key 和哈希一致 | 返回与首次一致的 202，提交 ID、时间和 location 一致 |
| 原账号仍可登录，已受理提交所在比赛之后被取消 | 同 key 同内容重放返回 409 `CONTEST_CANCELLED`，历史读取仍按原 GET 权限 |
| 会话已撤销、CSRF 不通过、赛中失去访问资格 | 按现有守卫顺序拒绝，响应无旧受理信息 |
| 不同账号复用同 key | 各按自己的记录和资格处理 |

回归测试检查重放及冲突前后的 submission/run/outbox 行数和缓存代次。写入竞争测试另验证成功业务写入只有一份。按 §1.7、§7.2、§7.3 核对授权及冲突规则，补充说明时保留已定稿的作用域与状态码。

## 5. 修正测试夹具与断言

- 将 `_counts()` 改成显式等待查询后返回三个计数。固定截止行锁、重放、跨账号作用域和冲突测试应实际执行到各自业务断言。
- 重试耗尽用例从 `judge_max_attempts - 1` 开始。由真实领取增加到上限，再在测试中注入一次已知基础设施失败，断言 Worker 返回 se、run 终态落库以及热榜失效。Dispatcher 租约耗尽用例按第 3 节独立覆盖。
- 取消后重放用例使用同一个已成功取得 202 的原账号。取消动作由管理员完成，原账号保持可发有效请求。账号禁用和会话撤销单独测试。根据现有守卫顺序断言准确状态码及错误码，避免把实际先发生的 CSRF 拒绝硬写成 401，也避免为了测试变更守卫顺序。
- 报名、取消报名、启用、禁用的每一步分别比较动作前后的代次。用已有的热榜记录确认影响，避免拿报名之前的旧代次比较导致假通过。
- 固定截止锁等待用例保持 `end_at` 不变。取锁前确认请求已等待，截止后放行，断言 409 及三表行数。四个临界点用例继续保留。

## 6. 真实链路、验收和交付

目标环境用隔离 PostgreSQL 17／Redis 7、锁定的 go-judge 和现有测试配置。临时 PostgreSQL 16／Redis 5 回退栈保持关闭。目标环境不可用时完成静态与可运行的定向验证，记录实际命令、具体错误和仍待验证项目。若 WSL 再次报告资源不足，保留现场，使用可用且获准的目标环境继续。这轮无需为了启动测试改动宿主全局配置。

### 6.1 同一 Worker 真实处理两次

复用已有真实沙箱夹具和独立测试队列。测试中应实际走 API → Dispatcher → Celery `oj.judge_run` → go-judge → 比赛榜单。Redis 诊断探针可继续用来定位连接问题，真实判题链路另行记录。真实沙箱相关测试沿用 `OJ_REAL_JUDGE=1` 条件入口。

1. 启动一个 `--pool=solo` 的 Worker 进程。测试队列与开发业务队列隔离。
2. 受理第一条正式提交并预热榜单，保存本次受理后的 cache generation 和待判数。通过现有 Dispatcher 将消息发送至隔离队列。
3. 等到对应 run 终态，再等到该场生成代次变化。对照第一条提交的评测结果和榜单待判、成绩。记录 Worker PID、run ID、判题结果与该次代次。
4. 同一进程继续受理并投递第二条独立正式提交，例如同场另一题。重复第 2、3 步。两次都要看到各自的代次变化及对应的分数更新，第二次仍能正常访问 PostgreSQL 和 Redis。
5. 超时输出脱敏日志摘要，保留异常与子进程退出信息，退出后清理本次测试的 Worker 进程。

### 6.2 门禁与状态回填

- 先跑 `tests/test_p5_remediation.py`、相关比赛与评测回归，再按原方案 §7 执行后端全量、独立真实沙箱、真实 Worker、Ruff／格式检查／mypy。隔离测试库上的测试会话顺序执行。
- 保留前端 Vitest、OpenAPI 类型、type-check、构建门禁。浏览器只补原 A6R 的缺口，走未报名 → 赛中报名 → 当前页面打开题面 → 提交，另看赛前只有数量。
- 按证据更新 A4、A6R 和实施状态。记录这轮的实际通过、失败、跳过与未运行项。交付可回退提交、父提交、变更文件、关键回归前后差异、真实链路和环境信息。交付状态为 P5-R 等待独立复核，P6 待开始。

目标环境可用后，从 `backend` 运行以下定向命令。后端全量与前端门禁命令见 [原方案 §7](P5_REMEDIATION_PLAN.md#7-验证与交付)。

```powershell
uv run --frozen python -u -m pytest -q tests/test_p5_remediation.py tests/test_contests.py tests/test_submissions.py tests/test_judge_units.py

$env:OJ_REAL_JUDGE = '1'
try {
    uv run --frozen python -u -m pytest -q tests/test_p5_worker.py tests/test_judge_real.py
} finally {
    Remove-Item Env:OJ_REAL_JUDGE
}
```

## 7. 可直接转发给执行 AI 的 Prompt

```text
请在 D:\Code\Python\fastapi-oj 继续完成 P5-R 收尾补修，基线是 adae713（父提交 b625864）。先读 AGENTS.md 和 docs/ 下的基线文档、P5_REMEDIATION_PLAN.md、P5_REMEDIATION_FOLLOWUP.md。保留已有工作区改动。按 P5_REMEDIATION_FOLLOWUP.md 第 2–6 节实施，以 A6R.7 和仍待验的 A6R 条目验收。

1. 先修回归夹具。_counts() 改成可实际执行的异步计数。Worker 重试耗尽测试从 judge_max_attempts - 1 开始，让领取增加到上限后再失败。取消比赛测试用曾实际取得 202 的同一原账号重放。会话撤销和 CSRF 拒绝按现有守卫断言。报名、取消报名、账号禁用/启用各检查本次动作前后的缓存代次。
2. 修个人 pending_count。未终态按正式提交累加。同题两条待判时个人和全榜都为 2，首 AC 罚时与 CE、SE 继续正确，保留旧 effective AC 的重判仍计待判。
3. 补 Dispatcher 的最后一次租约耗尽分支。保持现有锁序与 current/attempt 校验，实际提交 FINISHED/SE/LEASE_EXHAUSTED 后仅失效相关比赛榜。用预热榜单验证待判减少、未确认 SE 增加、旧 effective 保留。重复扫描无变化。
4. 修同账号跨两场有权比赛复用键的冲突。目标权限合法且哈希不同就返回 409 IDEMPOTENCY_KEY_CONFLICT，响应无旧受理信息。只有同哈希命中才验证并读取旧受理结果。保留原 202 重放、取消后 409 和当前权限检查，覆盖初查、加锁复查、写入冲突回滚路径。
5. 用同一实际 Celery Worker 进程连续跑两条真实 oj.judge_run。通过 API 受理，Dispatcher 投递到隔离队列，真实 go-judge 判题。每条独立检查 run 终态、缓存代次推进和榜单更新。诊断探针作为连接检查单独报告。
6. 在目标隔离栈先跑定向回归，再执行全量门禁和赛中报名浏览器走查。已停止的 PostgreSQL 16／Redis 5 回退栈保持关闭。目标环境受阻时记录实际错误与尚缺证据，保留对应验收项待验。

提交一个可回退的补修，回填 A4、A6R 和 IMPLEMENTATION_STATUS.md。交付提交号、父提交、修订前后证据、实际命令和结果、环境变更及待验项。P5-R 等待独立复核，P6 待开始。
```
