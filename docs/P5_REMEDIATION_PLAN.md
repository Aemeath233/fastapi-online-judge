# P5 审阅后补修方案与执行 Prompt

修订基线为 `b625864`，父提交为 `1d44e71`。本轮以 A6R 验收，A6 原交付记录继续作为 P5 基线。完整执行 Prompt 见第 8 节。

## 1. 复核结果与范围

独立复核实际跑过后端全量（254 通过、26 跳过）、Ruff、格式检查和 mypy。前端 50 项通过，类型检查和构建通过，Monaco 体积告警仍在。真实 go-judge 定向跑了 21 项，通过 21 项，另有 4 项未选中。P5 原有浏览器演练沿用 A6 记录，本轮报名问题由独立组件用例复现。

| 编号 | 已观察到的现象 | 主要入口 |
| --- | --- | --- |
| R1.1 | 榜单已预热时，新正式提交返回 202，下一次读榜待判数仍为 0 | `backend/app/services/contest_service.py` |
| R1.2 | run 已提交为终态 SE，热缓存仍显示待判 1、未确认 SE 0 | `backend/app/judge/runner.py` |
| R1.3 | 同一进程模拟两次 Celery 任务的事件循环调用 Redis 失效，结果为 `[True, False]`，第二次报告 `Event loop is closed` | `backend/app/tasks/judge.py`、`backend/app/core/redis_client.py` |
| R2 | 重建在旧快照读成 solved=0，与新 AC 的提交及失效交错后，旧成绩写进当前代缓存 | `backend/app/services/contest_standings.py` |
| R3 | 同题先 AC，之后有 1 次 CE、1 次 SE、2 个待判，个人行三个计数全为 0 | `backend/app/services/contest_standings.py` |
| R4 | 赛中报名成功后仍显示未报名，题目列表接口只调用过一次 | `frontend/src/views/ContestDetailView.vue` |
| R5 | 截止后同账号重放返回原 202。当前代码在检查比赛访问资格之前返回，A4 权限验收仍需补齐 | `backend/app/services/contest_service.py`、`docs/API_CONTRACT.md` §1.7、§7.3 |

复核附带的固定截止时刻测试已通过。锁持有者保持 `end_at` 不变，受理事务在截止前开始等待，锁在截止后释放，服务按锁后的数据库时间返回 409。把这一时序纳入仓库回归。

临时复核用例可参考 `%TEMP%\oj-p5-review-91001748\test_p5_review_probe.py` 和 `%TEMP%\oj-p5-review-91001748\ContestDetailReviewProbe.spec.ts`。若执行环境没有这两个文件，按本方案的输入与断言重建用例。P6 维护功能按原阶段安排。

## 2. R1 榜单失效与 Worker 连接生命周期

### 2.1 以已提交的事实触发失效

沿用 P4 的 Redis 代次方案。PostgreSQL 提交成功后推进受影响比赛的代次，保留短期 TTL 与 Redis 故障时的查库路径。事务回滚、旧 attempt 写入被拒绝和无写入的幂等重放都应保持现有代次。

| 事实变更 | 应看到的榜单变化 |
| --- | --- |
| 新正式提交受理 | 对应比赛待判数加一，`provisional` 更新 |
| 正式提交发布新有效结果（含重判） | 待判结束。用新的 effective run 重算成绩 |
| 确定性失败或基础设施重试耗尽，current run 落为终态 SE | 待判减少、未确认 SE 增加。保留旧 effective 成绩 |
| 创建重判、确认 SE | 先显示重判待判，在确认后减少未确认 SE。检查现有失效继续生效 |
| 报名、取消报名、启用或禁用参赛账号 | 受影响比赛的选手资格按当前事实刷新 |

终态 SE 处理要检查 `_finish` 或 `_requeue_or_se` 的实际结果。已经失去发布资格的旧 run 不应触发失效，也不应被记录为本次成功落库。选择能明确区分这两种结果的返回值或调用点，并沿用现有 submission → run 锁顺序、attempt token 校验和 SE 保留旧 effective 的行为。针对普通重试回队，未终态总量不变。

账号变更按报名或正式提交关联查询受影响场次，使用现有账号事务完成后的入口。比赛测试提交保持非正式，练习写入继续更新练习榜。Redis 失效失败应该留下必要关联字段，应用仍以成功提交的 PostgreSQL 结果响应。响应或日志不得包含源码、凭据或测试数据。验收 Redis 故障恢复时，用自然 TTL 说明陈旧窗口。

### 2.2 Worker 的异步资源归属

`judge_run_task` 当前为每条消息调用 `asyncio.run`，`get_redis` 返回进程内缓存的异步客户端。连接在第一次调用的循环上建立，下一条消息可能遇到已关闭的循环。普通 API 可以继续在自己的应用生命周期内复用连接。

在现有入口解决异步资源生命周期。可以按任务拥有并关闭资源，在事件循环关闭前归还客户端及数据库池中属于该循环的连接。也可以由 Worker 子进程持有自己的长期事件循环和连接。选择一种与当前部署的 Celery 池兼容的方案。说明创建、正常结束、异常清理、fork 后初始化和进程退出的行为。保留任务确认、Worker 丢失后的恢复、心跳与现有超时。

至少完成以下三项验证。

- 在真实隔离 Redis 中预热缓存。正式提交 202 后、正常结果发布后、确定性 SE 和重试耗尽 SE 后分别直接读榜，不等 TTL。
- 用同一个实际 Celery Worker 进程处理两条顺序任务。采集两次任务的结果、对应 Redis 代次和下一次榜单结果。测试进程内两次 `asyncio.run` 可以保留为快速回归。
- 注入 Redis 失效失败，确认已经提交的结果可从 PostgreSQL 读取。恢复后按实际 TTL 或正常失效重新命中。回归练习榜缓存与单次重判行为。

## 3. R2 重建代次与一致快照

`get_standings` 在查库前读取代次，`rebuild_contest_standings` 目前先算事实再读取代次。统一两条代码路径的顺序。读取或初始化代次后再建立数据库事实快照，计算结果只写那一代的键。可在写入前检查代次减少无用写入。Redis 不可用时仍能计算结果，恢复后生成的新代次与旧代次保持隔离。沿用当前随机代次和 15s TTL。

依据方案 §10.4，比赛配置和题目标号、参与者资格、正式提交、effective/current run 以及 SE 确认状态必须来自一致的 PostgreSQL 快照。可用单一 SQL 语句，或在独立只读事务第一次查询之前确定快照隔离级别。现有 API 的请求会话在进入榜单服务前已经读取比赛，需要考虑这一点，使用于计算的比赛配置与计分事实处于同一快照。直接查榜和 CLI 重建复用同一查询逻辑。

用两个独立会话和同步点验证以下时序。

1. 预热旧代榜单，启动读榜或 CLI 重建，将旧事实查询停在可控制的同步点。
2. 另一事务提交新 effective 结果或资格变更，并完成缓存失效。
3. 放行旧计算，下一次正常读取必须看到新结果。旧查询允许完成自己的请求。
4. 增加一个在读取榜单事实期间并发提交的用例，证明排名、选手资格和 pending/SE 取自同一快照。
5. 覆盖 Redis 缓存未命中、正常命中和隔离缓存清空后重建。校验排名、计数和题目状态，比较时允许 `generated_at` 不同。

同步用事件、屏障或实际数据库锁，所有等待设超时。跨截止这一项由数据库时钟控制，使用第 6 节的测试方法。

## 4. R3 分开算罚时与状态计数

按 `submitted_at, submission_id` 为每位选手的每道题排序。计分使用 `effective_run_id`，首次有效 AC 决定通过和该题罚时。只有首次 AC 之前的 WA、TLE、MLE、OLE、RE 参与该题罚时。未通过题汇总这些错误次数，罚时为 0。CE 与 SE 各自计数。

状态计数扫完整组正式提交。个人 `pending_count` 是其未终态 current run 对应的**提交数**。`ce_count` 按有效 CE 计，`se_count` 按 current SE 计。SE 已确认时仍保留 SE 计数，仅从 `unresolved_system_errors` 移除。单题已经有有效 AC 时保持 solved，即使后续提交或重判仍在等待。榜单级 `pending_count` 与未确认 SE 使用契约规定的正式提交范围，账号显示资格与正式提交资格分别处理。重判过程中可同时保留旧有效成绩并计一次待判。

使用下表中的固定输入做回归。

| 输入 | 预期 |
| --- | --- |
| A 在 +60s AC，随后各 1 CE、1 SE，另有同题 2 个等待中的正式提交 | solved=1、罚时 60s、A=solved。个人 pending=2、CE=1、SE=1。全榜 pending=2、未确认 SE=1、临时榜 |
| 上例确认整场唯一 SE | 个人 SE 仍为 1，未确认 SE=0。仍有待判时继续为临时榜 |
| 尚未通过的 B 题已有 WA 加两条待判 | B=pending，B 罚时为 0。该 WA 计入个人 wrong_count，待判增加 2 |
| 旧有效 AC 对应的提交开始重判 | 保留通过与原罚时，个人与全榜待判各加 1。重判成功后按新有效结果计算 |

复跑 A6 原有的首次 AC、WA 重判成 AC、AC 后移或消失、同刻按 submission id 排序、并列 1/1/3、管理员测试提交和禁用账号过滤用例。最终排序依然按解题数、罚时、最后一次计分 AC 的受理时间处理。

## 5. R4 报名成功后刷新当前题目

`ContestDetailView.vue` 收到报名 201 后，确认返回仍属于发起时的路由、页面加载代次与身份，更新报名状态，并加载一次当前比赛的题目。清除对这次报名已过时的未报名提示。题目加载失败时显示本次错误并保留已报名状态，提供可用的重试入口。赛前继续只展示题目数量。复用现有 API 与请求代次机制。

用真实 SFC 的 Vitest 测试覆盖正常报名、连续点击期间只发一次报名、题目加载失败后恢复，以及报名或题目请求期间切到另一场比赛或卸载。旧成功、旧错误和旧 `finally` 的影响限于原请求。浏览器确认一个未报名用户在赛中从比赛详情直接报名，当前页面立即显示题目链接，能够打开题面并提交，另核对赛前仍只显示数量。

## 6. R5 幂等重放、访问权限与截止边界

将接口契约 §1.7、§7.2、§7.3 对齐到同一处理顺序。所有能命中原受理记录的路径共用授权判定，含初查、取得并发保护后的复查和写入冲突回滚后的处理。沿用当前登录与 CSRF 规则、按 user/scope/key 查找记录及相同哈希返回原受理响应。

当前方案采用下列口径。先把比赛取消时的重放行为与赛后历史读取权限写清楚，再修改实现。

| 请求场景 | 预期结果 |
| --- | --- |
| 比赛仍为 published，普通截止后，原受理者身份有效且仍可访问该历史提交 | 同键同内容返回原 202，响应体、submission_id、submitted_at 和 location 一致 |
| 身份失效、会话撤销、账号禁用或 CSRF 不通过 | 走现有鉴权拒绝响应，响应体不含原受理信息 |
| 当前身份在赛中已失去访问资格 | 按契约的比赛访问规则拒绝 |
| 比赛已取消 | POST 提交与重放返回 409 `CONTEST_CANCELLED`。历史详情、源码按比赛读取接口的现有权限处理 |
| 比赛为草稿或不存在，或当前用户无法读取对应历史提交 | 按契约返回访问错误，私有资源统一 404 |
| 权限有效，同用户同 scope 的键已存在，但请求哈希不同 | 409 `IDEMPOTENCY_KEY_CONFLICT`，响应不含原受理信息 |
| 同键由别的账号使用 | 独立幂等作用域，按该账号自己的资格与受理状态处理 |

重放读取已落库的受理结果。历史提交维持受理时绑定的版本、语言环境和正式资格。正常重放不重新检查比赛截止时间、配额或语言当前是否启用，不写新 submission、run、outbox 或缓存代次。新请求仍按数据库时间和现有资格执行完整受理检查。

在测试数据库中检查四个边界 `start_at - 1µs`、`start_at`、`end_at - 1µs`、`end_at`，以微秒或该数据库可比较的精度传入可控时钟。另按以下步骤做真实锁等待测试。

1. 建立一个固定的 `end_at`，在独立会话持有比赛行锁前提交配置。
2. 发起受理事务，以事件或 PostgreSQL 锁状态确认在截止前进入等待。
3. 用数据库时间等待到截止，再释放行锁。测试中的比赛 `end_at` 始终固定。
4. 断言 409 `CONTEST_ENDED`，提交、run、outbox 行数不变。临时使用事务开始时钟时，该用例应能失败。

把普通截止后重放、授权拒绝和行数断言纳入 A4 的比赛截止重放项。回归赛后完成的正式评测仍正确计分，以及比赛历史提交在普通提交路由继续遵循比赛隔离契约。

## 7. 验证与交付

以 `b625864` 为基线验证关键回归能捕获已确认故障，再实现和复跑。从正常 API、CLI 和 Worker 入口验证，保留使用同步点的并发用例，并分开记载测试替身与真实服务结果。

在 Windows PowerShell 中使用仓库的测试环境覆盖与每轮独立文件存储。PostgreSQL 和 Redis 使用隔离测试栈。真实 Worker 走查用独立队列和测试配置。后端全量与真实沙箱测试按顺序执行。

```powershell
# 在仓库根目录
wsl -d Ubuntu -- bash -lc 'cd /mnt/d/Code/Python/fastapi-oj/deploy && docker compose -p fastapi-oj-test -f compose.test.yml up -d'

# 在 backend
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen mypy app
uv run --frozen python -u -m pytest -q

# 真实 go-judge 未启动时，启动现有镜像与代理
wsl -d Ubuntu -- bash -lc 'cd /mnt/d/Code/Python/fastapi-oj/deploy && docker compose -f compose.dev.yml up -d judge judge-proxy'

# 在 backend 单独运行真实沙箱测试
$env:OJ_REAL_JUDGE = '1'
try {
    uv run --frozen python -u -m pytest -q tests/test_judge_real.py
} finally {
    Remove-Item Env:OJ_REAL_JUDGE
}

# 在 backend 导出本轮 OpenAPI
uv run --frozen python -c "from app.main import create_app; import json, pathlib; pathlib.Path('../docs/openapi.json').write_text(json.dumps(create_app().openapi(), ensure_ascii=False, indent=2) + chr(10), encoding='utf-8')"

# 在 frontend，根据仓库的 OpenAPI 文件生成类型
pnpm gen:api
pnpm test
pnpm type-check
pnpm build
```

核对 API 契约、OpenAPI 和生成类型。如果只有行为说明变化，确认生成结果符合预期。当 Worker 或数据库代码发生改动，用真实测试环境走通 API → Dispatcher → 同一 Celery Worker → go-judge → 榜单，记录连续两条消息、至少一个赛后场景与实际缓存刷新结果。前端完成一次赛中报名无刷新走查。保留现有锁文件策略，记录环境变更、已知限制和受阻项目。

更新 `ACCEPTANCE_CHECKLIST.md` 的 A6R 与相应 A4 条目，按实际证据勾选，并在 `IMPLEMENTATION_STATUS.md` 回填命令、结果与下一步。提交一个可回退的 P5-R 提交，报告提交号和父提交、每项修复文件、关键回归、真链路结果与未通过项。P5-R 交付后等待独立复核，通过后进入 P6。

## 8. 可直接转发给执行 AI 的 Prompt

```text
请在 D:\Code\Python\fastapi-oj 执行 P5 审阅后补修。P5 业务交付基线是 b625864（父提交 1d44e71），本轮验收为 A6R，涉及截止重放的证据同时回填 A4。

先读根目录的 AGENTS.md，以及 docs/ 下的 IMPLEMENTATION_STATUS.md、IMPLEMENTATION_PLAN.md、API_CONTRACT.md、AI_EXECUTION_PROMPTS.md、ACCEPTANCE_CHECKLIST.md 和 P5_REMEDIATION_PLAN.md。检查当前 Git 状态，保留工作区里的规划文档与用户改动。按 P5_REMEDIATION_PLAN.md 第 2–7 节落实以下五组修订。

1. 榜单失效与 Worker 连接生命周期。正式提交 202 后，热缓存下次读取要计入待判。正常结果、重判结果、确定性 SE 和重试耗尽 SE 实际提交后都要刷新相应榜单。回归报名、账号状态、重判开始和 SE 确认的失效。沿用 effective/current 和 attempt token 语义。用同一个实际 Celery Worker 进程处理两条任务，证实两次 Redis 代次更新均成功，消除第二次 Event loop is closed。
2. 榜单重建。先确定缓存代次，再取一致的 PostgreSQL 事实快照。GET 与 CLI 共用计分口径。并发提交新结果并推进缓存代次后，旧快照不能进入新代键。加确定性并发回归和 Redis 故障回源回归。
3. 榜单计数。首个 effective AC 决定计分与罚时上界。其后提交仍计 CE、SE 和待判。待判按提交数。保留 current/effective 的职责，确认 SE 后保留原始 verdict 和已记的 SE 次数，清除未确认数。覆盖 AC 后 CE=1、SE=1、同题待判=2，罚时保持首次 AC 的时间。
4. 赛中报名页。报名成功后在当前页面重取题目、清除旧资格提示，用户无需刷新。回归连点、跨比赛切路由、组件卸载和题目加载失败。用浏览器验证赛中报名到打开题面和提交，赛前只显示数量。
5. 截止时间和重放。正常截止后，满足当前访问权限的原受理人用同键同内容重放仍返回原 202，且只产生一次 submission/run/outbox。所有重放分支共用授权检查。按方案中的默认口径在 API_CONTRACT.md §7.3 补充已取消时 POST 返回 409 CONTEST_CANCELLED，历史读取沿用比赛 GET 的权限。用真实 PostgreSQL 行锁验证在固定 end_at 之前开始等待、截止之后取得锁后返回 409。补齐 A4 当前权限检查证据。

用真实隔离 PostgreSQL/Redis 做热缓存、重建交错和时间窗检查。查阅临时复核文件或按方案复建用例。关键回归先验证能捕获原缺陷，再复跑修复。运行 Ruff、格式检查、mypy、后端全量、独立真实沙箱测试、前端 API 类型生成、Vitest、type-check、build，以及方案中的 Worker 与浏览器验收。把实际运行结果和跳过原因分开记录。

按实际证据回填 A4、A6R 和实施状态，提交可回退的补修。交付时给出提交号、父提交、工作区状态、五组改动位置、修订前后证据、实际测试结果和环境变更。交付状态为 P5-R 等待复核，P6 仍为待开始。
```
