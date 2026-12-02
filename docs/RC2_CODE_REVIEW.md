# FastAPI OJ RC2 全站质量审查

审查日期为 2026-12-02，基线为 `main` 上的 `5bb3334338939ef63a58f6f763a06502b48289bd`。开始时工作区干净。本地比 GitHub `origin/main` 的 `879966e` 多一个批量发布提交，审查以本地完整源码为准。

## 结论

RC2 尚不能签收。优先处理正式评测恢复、比赛发布和参赛状态、草稿数据可靠性、账号归属与语言能力。本轮调查记录 27 项，其中 P1 11 项、P2 15 项、P3 1 项。15 项实测复现、9 项静态确认、3 项待进一步验证。当前抽查未确认为 P0。整改顺序见 [RC2 整改方案](RC2_REMEDIATION_PLAN.md)。

本轮保留现有业务实现。审计依据包括仓库规则、README、接口契约、实施方案、验收清单、阶段执行记录和 A8.9 交付报告。历史结果用于选取对照和边界，新结果来自本轮隔离环境。

## 环境和观察方式

- WSL2 Ubuntu 中启动独立 Compose 项目 `fastapi-oj-rc2-5bb3334`，独立 PostgreSQL `oj_rc2`、Redis、测试数据和备份卷。按生产迁移服务启动 API、Dispatcher、单并行 Worker、单并行 Linux go-judge、同源 Nginx 和本地 TLS 入口。PostgreSQL 17.11，迁移 `0010_java21`，Redis 7.4.12，Docker 29.9.3、Compose 5.7.0、go-judge 1.14.0 Java 21 镜像。本地 HTTP 18982、HTTPS 18983，仅绑定回环。
- 以当前业务源码对应的 `ecs-bulk-publish` 后端与前端镜像启动，数据库和卷为新建。邮件使用独立 Mailpit 1.34.1，API 经 STARTTLS 和隔离证书信任发送。生产模式拒绝明文 SMTP，该预检行为符合源码配置规则。
- Playwright 1.60.0、Chromium 148.0.7778.96，使用独立匿名、用户和管理员浏览器上下文，主要视口 1440×940 与 390×844。记录 API 方法/状态次数、未捕获页面错误、结果与按需数据库回读。会话凭据、邮箱验证码、源码全文和私有测试文件不进审查证据。
- 单独后端回归项目 `fastapi-oj-rc2-test` 使用 `compose.test.yml` 与 15432/16379。恢复饥饿以该项目的真实库复现，与浏览器业务数据分离。生产和远端部署未参与故障注入。

### 可复跑路径

在仓库根目录执行浏览器脚本。先按生产编排启动独立堆栈，配置仅回环的 HTTPS 入口、本地 Mailpit STARTTLS 和专用数据库，执行 `seed-demo` 与隔离管理员初始化，再通过进程环境提供 `OJ_RC2_ADMIN_USER`、`OJ_RC2_ADMIN_PASSWORD`。使用一次性测试账号，保留邮件跨用途的 60 秒冷却行为。

```powershell
uv run --no-project --python 3.12 --with playwright==1.60.0 playwright install chromium
uv run --no-project --python 3.12 --with playwright==1.60.0 python frontend/e2e/rc2_smoke.py --origin https://127.0.0.1:18983 --mail http://127.0.0.1:18985 --evidence "$env:TEMP/rc2-browser-smoke.json"
```

脚本实际断言邮件注册和重置、样例与自定义输入、正式评测、源码权限、收藏、题单、题解、个人页与管理入口。针对故障的浏览器注入及数据库夹具的复现条件见各问题。CI 分层方案见整改方案。

## 运行结果和覆盖范围

| 范围 | 本轮确认 | 尚需扩展的验证 |
| --- | --- | --- |
| 公开与移动端 | 匿名首页、题库、比赛、提交记录、练习榜走查，390 px 页面无横向溢出。未知资源 404、匿名及普通用户访问管理 API 404 | 更窄屏、缩放、键盘与减弱动效的交叉矩阵 |
| 注册、登录、退出、找回 | 浏览器经真实 SMTP 收信注册，HTTPS 下 Cookie 为 Secure、HttpOnly、SameSite=Lax。移动端邮件重置、旧会话 401、新密码登录、跨标签退出和换人有实测。管理员禁用/启用、发放与关闭凭据、使用凭据重置后再登录通过 | 正式 SMTP 供应商、长期退信和代理链来源隔离 |
| 个人页与互动 | 普通用户真实 AC 后收藏、建题单并加入、个人提交日历、发布题解和匿名读取。匿名读他人正式提交源码 404 | 昵称/绑定邮箱在途切号、题单改名与删除、题解编辑和撤回的独立重跑 |
| 题库、编辑、提交 | 浏览器题库搜索、返回丢失、草稿失败与清空、匿名迁移缺口。真实 Python 样例输出 3、定制输入输出 42，练习在原题页 AC 2/2，详情读取本人源码。Linux 定向覆盖 C++、Python、Java | 改号/旧号复用、完整筛选分页组合、Windows 原生矩阵、移动编辑器触屏 |
| 比赛 | 报名、取消、再次报名，服务端与页面的开赛时钟对照，同路由换号复现。真实比赛提交 AC，浏览器回读本人源码及比赛提交历史。重判后的有效状态见数据库与 Worker 证据 | 结束边界和临界写操作、比赛榜自动刷新以及开始后固定版本的组合故障注入 |
| 管理后台 | 五个一级页面均由真实浏览器登录访问。浏览器多选导入中有效和损坏 ZIP 各一，上传测试集并在重新打开的详情发布成私有。真实管理 API 批量公开及幂等重判已验证。实测未保存的比赛配置会按旧值发布 | 完整后台表单的校验/中断/切号组合，尤其测试集大 ID 和管理写互斥 |
| 运维与部署 | Compose 空库迁移，HTTPS 与就绪探针。真实 Worker 判题及批量重判。真实 PostgreSQL 的 51 项恢复扫描。串行备份恢复 | 双来源外层反代、混合排队容量、同目标并发恢复、恢复库跨容器切换后的完整 E2E |

辅助门禁使用基线源码。后端 `uv run --frozen pytest -q tests tests_unit` **374 passed / 59 skipped**，耗时 202.50 秒。独立测试库以 `OJ_REAL_JUDGE=1` 运行 `tests/test_judge_real.py tests/test_p5_worker.py` **31 passed**，耗时 60.51 秒。覆盖三种语言及持续 Worker，跳过项仍按条件记录。前端 `pnpm test` **27 文件 / 164 passed**，类型检查和生产构建通过，Monaco 包体积提示仍在。仓库 OpenAPI 的 76 个路径与应用导出一致，前端生成类型无差异。

浏览器常规闭环脚本记录 **11 个检查项，0 个未捕获页面异常**。正常匿名和会话撤销产生的 401 与控制台资源提示保留在计数中。故障注入另计，200 HTML 来自浏览器替换。正式练习提交 #4 当前/有效 run 均为 AC。正式比赛提交 #5 已生成 generation 2，当前与有效 run 一致。相同幂等键的管理批量重判回读同一批次。串行备份 0.22 秒，隔离新库及同卷子目录恢复 0.71 秒，校验 4 套件、8 测试点、16 文件。该备份代表本次小数据流程验证。

API 日志核对请求方法与状态，Dispatcher 日志有正式提交投递记录，Worker 日志有 `oj.judge_run` 发布、`oj.trial_run` 完成和过期丢弃。go-judge 日志有真实 `/run` 及输出文件回收。PostgreSQL 回读正式提交指针、管理员审计事件和迁移版本。见 [脱敏运行摘要](rc2-evidence/run-summary.json)。

## 分级与证据

- **P0** 代表严重权限越界、广泛不可用或不可恢复的数据破坏。**P1** 影响真实主路径、数据可靠性或比赛/评测正确性，作为 RC2 签收门禁。**P2** 为高频体验、异常诊断或恢复边界。**P3** 为可访问性及低影响改进。
- **实测** 有当前浏览器、真实后端或隔离故障注入的对照。**静态** 由当前代码路径确认，复现方案和需要补验的运行变体单列。**待验证** 是风险假设，需要可控试验才能定性。
- 文件行号均对应审查基线。通过路径只证明表中所列内容和环境。

| 编号 | 优先级 | 证据 | 问题 |
| --- | --- | --- | --- |
| RC2-001 | P1 | 实测 | 草稿写失败仍报已保存 |
| RC2-002 | P1 | 静态 | 修改 Slug 会断开草稿关联 |
| RC2-003 | P2 | 实测 | 清空草稿后自动保存又建键 |
| RC2-004 | P2 | 实测 | 登录返回后匿名草稿未恢复 |
| RC2-005 | P1 | 实测 | 清空源码缺少确认或恢复 |
| RC2-006 | P2 | 实测 | 非 A+B 题也预填完整加法解 |
| RC2-007 | P1 | 实测 | 比赛停留页面不会跨阶段 |
| RC2-008 | P1 | 实测 | 同页换账号后仍显示旧报名结果 |
| RC2-009 | P2 | 实测 | 比赛榜需手动刷新 |
| RC2-010 | P1 | 实测 | 有未保存配置时发布旧比赛 |
| RC2-011 | P1 | 静态 | 比赛写操作彼此可交叠 |
| RC2-012 | P2 | 实测 | 旧运行结果未标记为旧 |
| RC2-013 | P2 | 静态 | 试运行限制低于正式评测且未说明 |
| RC2-014 | P1 | 实测 | 任务过期后仍被显示为排队 |
| RC2-015 | P1 | 实测 | 禁用的语言仍可出现在题页 |
| RC2-016 | P1 | 实测 | 恢复前 50 条筛完才判断能否重投 |
| RC2-017 | P2 | 待验证 | 长试运行占用单 Worker 的实测影响 |
| RC2-018 | P1 | 静态 | 题库旁路 Auth Store 清理会话 |
| RC2-019 | P2 | 静态 | 请求生命周期和超时行为不一致 |
| RC2-020 | P2 | 实测 | 成功响应的无效 JSON 变成 null |
| RC2-021 | P2 | 静态 | CSRF 刷新和重试使用分散 |
| RC2-022 | P2 | 静态 | 上传成功后测试集 ID 转为 JS Number |
| RC2-023 | P2 | 实测 | 题库返回丢失筛选与分页上下文 |
| RC2-024 | P3 | 静态 | 题目管理的行点击缺少键盘导航等价入口 |
| RC2-025 | P2 | 待验证 | 同目标并发恢复仍靠操作者避免 |
| RC2-026 | P2 | 静态 | 重判批次的显式重试无法复用原幂等键 |
| RC2-027 | P2 | 待验证 | 反代层变更时需复测来源 IP 归属 |

## 缺陷与待验证项

### RC2-001 草稿写失败仍报已保存

- **优先级与证据** P1 · 实测
- **影响与源码** 练习与比赛编辑器、浏览器存储。[frontend/src/composables/drafts.ts:26-39](../frontend/src/composables/drafts.ts#L26-L39)，[frontend/src/views/ProblemDetailView.vue:125-147](../frontend/src/views/ProblemDetailView.vue#L125-L147)，[frontend/src/views/ContestProblemView.vue:132-155](../frontend/src/views/ContestProblemView.vue#L132-L155)。
- **复现步骤** 在隔离 Chromium 页对草稿键注入 `QuotaExceededError`，编辑源码并等待 400 ms。先记录原存储值，再回读。
- **实际行为** 页面显示「草稿已自动保存到本机」，回读没有新编辑内容。
- **预期行为** 保存失败时提示当前编辑仍在内存、刷新可能丢失，保留复制及重试入口。
- **根本原因** 存储工具吞掉异常且无返回值，调用方无条件设置成功状态。
- **推荐修复** 保存与清理返回明确结果。源码写入与最近编辑索引分开报告，避免索引失败被误报成源码写入失败。
- **回归方案** Vitest 覆盖配额与索引失败。浏览器注入异常，断言真实存储值、提示、编辑器及修复后重试。

### RC2-002 修改 Slug 会断开草稿关联

- **优先级与证据** P1 · 静态
- **影响与源码** 练习与比赛编辑器、继续做题。[frontend/src/views/ProblemDetailView.vue:77-82](../frontend/src/views/ProblemDetailView.vue#L77-L82)，[frontend/src/views/ContestProblemView.vue:84-89](../frontend/src/views/ContestProblemView.vue#L84-L89)，[frontend/src/composables/drafts.ts:13-16](../frontend/src/composables/drafts.ts#L13-L16)，[frontend/src/components/RecentPractice.vue:28-39](../frontend/src/components/RecentPractice.vue#L28-L39)，[backend/app/services/problem_service.py:231-239](../backend/app/services/problem_service.py#L231-L239)。
- **复现步骤** 给练习题保存草稿，用管理员修改其编号，再用新编号打开。另测旧编号被分配给另一题。
- **实际行为** 源码按 Slug 构造键，继续做题也用旧 Slug 查题。改号后旧键无法按新地址读取。重配编号的历史键归属有待实测。
- **预期行为** 草稿用稳定字符串 ID 隔离，改号仍能读回且旧编号复用不会串题。
- **根本原因** 导航标识同时承担本地数据身份，比赛也依赖可变 Slug。
- **推荐修复** 定义 v2 键，练习用 problem ID，比赛用 contest ID 与稳定的题目绑定身份。旧键只在有可靠归属时迁移，歧义或已失联记录保留导出。禁止复制到后来占用同 Slug 的另一题。
- **回归方案** 浏览器改号、旧号复用、跨语言/比赛/账号、读写失败和迁移中断重试。

### RC2-003 清空草稿后自动保存又建键

- **优先级与证据** P2 · 实测
- **影响与源码** 练习与比赛草稿生命周期。[frontend/src/views/ProblemDetailView.vue:150-155](../frontend/src/views/ProblemDetailView.vue#L150-L155)，[frontend/src/views/ProblemDetailView.vue:288-297](../frontend/src/views/ProblemDetailView.vue#L288-L297)，[frontend/src/views/ContestProblemView.vue:157-162](../frontend/src/views/ContestProblemView.vue#L157-L162)，[frontend/src/views/ContestProblemView.vue:308-322](../frontend/src/views/ContestProblemView.vue#L308-L322)。
- **复现步骤** 编辑后确认本地键存在，清空，等待自动保存，再离页回读。
- **实际行为** 练习页删除后约一个防抖周期又写回模板。比赛页存在同形分支，未运行该变体。
- **预期行为** 清空后当前键保持删除，第一次人工编辑才重新写入。
- **根本原因** 程序性赋值触发源码 watcher，离页还可能按当前状态回写。
- **推荐修复** 明确变更来源与 dirty 状态，让恢复、清空、切换和离页都遵守同一持久化规则。
- **回归方案** 假定时器加浏览器回读，覆盖旧定时器挂起、清空、离页、同页人工重写。

### RC2-004 登录返回后匿名草稿未恢复

- **优先级与证据** P2 · 实测
- **影响与源码** 身份切换与练习编辑器。[frontend/src/views/ProblemDetailView.vue:77-82](../frontend/src/views/ProblemDetailView.vue#L77-L82)，[frontend/src/views/ProblemDetailView.vue:119-122](../frontend/src/views/ProblemDetailView.vue#L119-L122)，[frontend/src/views/ProblemDetailView.vue:274-287](../frontend/src/views/ProblemDetailView.vue#L274-L287)，[frontend/src/views/ProblemDetailView.vue:457-459](../frontend/src/views/ProblemDetailView.vue#L457-L459)，[frontend/src/views/LoginView.vue:23-27](../frontend/src/views/LoginView.vue#L23-L27)。
- **复现步骤** 匿名编辑带标记的代码，点「登录后提交」，登录后回到同一道题。
- **实际行为** 匿名键确实保留了标记。登录后编辑器展示账号草稿或默认模板，页面没有取回入口。
- **预期行为** 登录后可自然继续本题。已有不同账号草稿时由用户选择，账号间内容继续隔离。
- **根本原因** 恢复只查当前用户的键。登录目标只带返回路径。
- **推荐修复** 限当前题/语言和本次登录跳转提供匿名草稿恢复。目标有冲突时预览，再由用户明确选取，处理成功后保留短时恢复能力。
- **回归方案** 匿名编辑→登录→恢复。用户草稿冲突、拒绝、跨号、跨题和登录前离开。

### RC2-005 清空源码缺少确认或恢复

- **优先级与证据** P1 · 实测
- **影响与源码** Monaco 编辑器、草稿。[frontend/src/views/ProblemDetailView.vue:150-155](../frontend/src/views/ProblemDetailView.vue#L150-L155)，[frontend/src/views/ProblemDetailView.vue:445-447](../frontend/src/views/ProblemDetailView.vue#L445-L447)，[frontend/src/views/ContestProblemView.vue:157-162](../frontend/src/views/ContestProblemView.vue#L157-L162)，[frontend/src/components/CodeEditor.vue:44-53](../frontend/src/components/CodeEditor.vue#L44-L53)。
- **复现步骤** 输入辨识源码，点击清空，检查是否有确认，再在 Monaco 撤销。
- **实际行为** 无对话框，Ctrl+Z 未恢复清空前的源码，原键已被替换。
- **预期行为** 有实际内容时确认或提供可靠撤销，取消应保留原内容和原键。
- **根本原因** 点击直接删除，外部值变更调用 editor.setValue。没有额外可恢复快照。
- **推荐修复** 有内容变化时确认，并按当前草稿所有权保留一次恢复快照。空或原始模板保持轻量。
- **回归方案** 浏览器覆盖取消、确认、撤销、切语言和切题。确认过期快照不会跨身份恢复。

### RC2-006 非 A+B 题也预填完整加法解

- **优先级与证据** P2 · 实测
- **影响与源码** 练习与比赛编辑器模板。[frontend/src/composables/drafts.ts:101-134](../frontend/src/composables/drafts.ts#L101-L134)，[frontend/src/views/ProblemDetailView.vue:119-122](../frontend/src/views/ProblemDetailView.vue#L119-L122)，[frontend/src/views/ContestProblemView.vue:126-130](../frontend/src/views/ContestProblemView.vue#L126-L130)。
- **复现步骤** 导入一道题面要求乘法的隔离题，公开后用全新浏览器打开，选 C++。
- **实际行为** 编辑器预置读取两数并输出 a+b 的完整实现，测试数据与正式判题运行未因此被修改。
- **预期行为** 新题只显示中性语言骨架，既有草稿仍优先。
- **根本原因** 三种语言的模板是全局 A+B 代码，页面不按题目区分。
- **推荐修复** 替换为可编译、无求解逻辑的基础骨架。旧草稿迁移需区分未经编辑的历史模板与实际源码。
- **回归方案** 非演示题、比赛、三种语言、旧手写 A+B 和空草稿归档。

### RC2-007 比赛停留页面不会跨阶段

- **优先级与证据** P1 · 实测
- **影响与源码** 比赛详情、报名窗口与题目入口。[frontend/src/views/ContestDetailView.vue:38-59](../frontend/src/views/ContestDetailView.vue#L38-L59)，[frontend/src/views/ContestDetailView.vue:66-104](../frontend/src/views/ContestDetailView.vue#L66-L104)，[frontend/src/views/ContestDetailView.vue:163-170](../frontend/src/views/ContestDetailView.vue#L163-L170)。
- **复现步骤** 创建即将开始且可报名的比赛，报名后留在详情，等管理 API 确认到达 running，再刷新作对照。
- **实际行为** API 已是 running，详情仍为「未开始」。人工刷新后变为「进行中」。
- **预期行为** 留页跨报名和开赛边界后更新阶段、按钮与题目，最终资格仍由服务端裁决。
- **根本原因** 时间计算直接取一次响应的 server_time，页面只在路由变化时重载。
- **推荐修复** 用服务端时间作为基准安排边界刷新，重新可见时校时。到边界先重取权限和题目，再展示可操作状态。
- **回归方案** 真实短比赛与 Vitest 假时钟，覆盖开闭报名、开赛、结束、挂起恢复、切赛和后端拒绝。

### RC2-008 同页换账号后仍显示旧报名结果

- **优先级与证据** P1 · 实测
- **影响与源码** 比赛详情、登录态与 CSRF 写操作。[frontend/src/views/ContestDetailView.vue:66-68](../frontend/src/views/ContestDetailView.vue#L66-L68)，[frontend/src/views/ContestDetailView.vue:116-169](../frontend/src/views/ContestDetailView.vue#L116-L169)，[frontend/src/App.vue:11-31](../frontend/src/App.vue#L11-L31)。
- **复现步骤** 普通用户 A 报名，另一标签退出并登录 B，返回原标签，同一比赛不导航。
- **实际行为** 顶栏变为 B，原详情仍显示「已报名」，B 的同源 API registration.registered 为 false。
- **预期行为** 会话换代马上清除个人报名/题目访问状态，重取当前身份数据，旧操作不得继续发送或回填。
- **根本原因** 注册动作只捕获 isAuthenticated 布尔值，详情只监听路由，缺用户 ID 与会话代次。
- **推荐修复** 详情、题目和报名请求统一 owner 判定，CSRF 前后检查。身份变化取消旧 GET 并清空个人区域。
- **回归方案** 真实跨标签 A→B、同账号重新登录、旧报名成功/错误迟到和未发送写中止。

### RC2-009 比赛榜需手动刷新

- **优先级与证据** P2 · 实测
- **影响与源码** 比赛榜单、评测终态同步。[frontend/src/views/ContestStandingsView.vue:31-65](../frontend/src/views/ContestStandingsView.vue#L31-L65)，[frontend/src/views/ContestStandingsView.vue:72-85](../frontend/src/views/ContestStandingsView.vue#L72-L85)。
- **复现步骤** 在管理 API 确认 running 后，用报名用户打开比赛榜，观察同源 GET 12 秒，再点击刷新。
- **实际行为** 首次请求 200，后续 12 秒没有自动 GET，点击刷新立即收到 200。服务端缓存有独立失效，页面实现只有路由、分页、重试和刷新入口触发读取。
- **预期行为** 赛中适度刷新，离页与隐藏时停，并在结算稳定后降低频率或停止。
- **根本原因** 缺榜单刷新生命周期。
- **推荐修复** 用单在途轮询，保留分页，按可见性/比赛状态/临时结算标记调频。失败时保留最后有效结果。
- **回归方案** 真实双页评测触发榜单变化。用计数器验证隐藏、恢复、路由切换和终止请求数。

### RC2-010 有未保存配置时发布旧比赛

- **优先级与证据** P1 · 实测
- **影响与源码** 比赛管理详情、发布。[frontend/src/views/admin/AdminContestDetailView.vue:206-270](../frontend/src/views/admin/AdminContestDetailView.vue#L206-L270)，[frontend/src/views/admin/AdminContestDetailView.vue:360-365](../frontend/src/views/admin/AdminContestDetailView.vue#L360-L365)，[frontend/src/views/admin/AdminContestDetailView.vue:418-451](../frontend/src/views/admin/AdminContestDetailView.vue#L418-L451)。
- **复现步骤** 在草稿比赛里修改标题，直接点击发布，按管理 API 回读。
- **实际行为** 发布成功，数据库仍保存原标题。已观察到的是标题，版本绑定的并发变体另测。
- **预期行为** 点击发布明确保存并发布当前配置，或要求先保存，避免以旧配置成功发布。
- **根本原因** 保存发送表单，发布只发送目标 ID。页面缺少 dirty 阻止条件。
- **推荐修复** 采用提交快照做 dirty 检测，先阻止无意发布。若产品需要保存并发布，另经契约审查设计事务入口。
- **回归方案** E2E 旧标题、标签及版本未保存时发布被阻止。保存重读后再发布，核对快照和绑定。

### RC2-011 比赛写操作彼此可交叠

- **优先级与证据** P1 · 静态
- **影响与源码** 保存、发布、取消比赛。[frontend/src/views/admin/AdminContestDetailView.vue:42-44](../frontend/src/views/admin/AdminContestDetailView.vue#L42-L44)，[frontend/src/views/admin/AdminContestDetailView.vue:206-303](../frontend/src/views/admin/AdminContestDetailView.vue#L206-L303)，[frontend/src/views/admin/AdminContestDetailView.vue:360-372](../frontend/src/views/admin/AdminContestDetailView.vue#L360-L372)。
- **复现步骤** 人为延迟保存 PATCH，触发发布。另在取消确认打开时发起保存，交换返回顺序。
- **实际行为** 每种操作各有 pending，只防同按钮重复，页面代次判定无法分辨同一个比赛的两个写响应。数据库状态守卫仍由后台执行。
- **预期行为** 一次只允许一个同比赛变更占用页面，确认环节也属于操作生命周期。
- **根本原因** 没有跨动作互斥和单次操作身份。
- **推荐修复** 统一管理页写状态，固定操作 ID、比赛和会话归属，确认、CSRF、响应和 finally 都复核。后端仍保持原状态检查。
- **回归方案** 受控 Promise 对三种配对作请求数量和迟到响应断言。真实比赛时限冲突返回原业务码。

### RC2-012 旧运行结果未标记为旧

- **优先级与证据** P2 · 实测
- **影响与源码** 代码运行面板、编辑器。[frontend/src/components/PracticeTrial.vue:33-58](../frontend/src/components/PracticeTrial.vue#L33-L58)，[frontend/src/components/PracticeTrial.vue:74-129](../frontend/src/components/PracticeTrial.vue#L74-L129)，[frontend/src/components/PracticeTrial.vue:161-181](../frontend/src/components/PracticeTrial.vue#L161-L181)。
- **复现步骤** 运行 print(197)，得到输出后改源码为 print(211) 并修改输入，不再运行。
- **实际行为** 面板仍展示输出 197，无旧结果标记。
- **预期行为** 结果应绑定运行时源码、语言、模式、输入和样例身份。内容变化后显示明确的过期提示或清空。
- **根本原因** 请求构造了 body 快照，但结果只绑定任务 ID，未保留与当前编辑态可比的快照。
- **推荐修复** 保存本次运行的轻量签名与必要显示元数据，切换上下文继续丢弃历史任务。
- **回归方案** 真实浏览器覆盖改代码、改语言、改输入、换样例、运行中修改及迟到响应。

### RC2-013 试运行限制低于正式评测且未说明

- **优先级与证据** P2 · 静态
- **影响与源码** 运行、正式评测与题目限制文案。[backend/app/judge/trial.py:145-148](../backend/app/judge/trial.py#L145-L148)，[backend/app/judge/runner.py:365-394](../backend/app/judge/runner.py#L365-L394)，[frontend/src/components/PracticeTrial.vue:132-181](../frontend/src/components/PracticeTrial.vue#L132-L181)。
- **复现步骤** 选正式墙钟限制超 3 秒或输出上限超 64 KiB 的题，使用相同环境执行仅超过试运行阈值的程序。
- **实际行为** 试运行额外将墙钟压到 3 秒、CPU 不超过该墙钟、输出限制为 64 KiB。右侧表单不显示这组阈值。
- **预期行为** 让用户区分试运行结果与正式评测。受控资源上限继续有效。
- **根本原因** 试运行限额在 Worker 内悄然裁剪，界面只显示正式题目限制。
- **推荐修复** 优先在运行区解释有界限额。需要动态精确值时先确定契约中兼容字段，再根据实际生效限制展示。
- **回归方案** 两个阈值两侧的 Linux 真实运行、分别验证正式资源限制不被试运行改写。

### RC2-014 任务过期后仍被显示为排队

- **优先级与证据** P1 · 实测
- **影响与源码** 试运行 Redis 状态、Celery、用户轮询。[backend/app/services/trial_runs.py:19-20](../backend/app/services/trial_runs.py#L19-L20)，[backend/app/services/trial_runs.py:85-94](../backend/app/services/trial_runs.py#L85-L94)，[backend/app/services/trial_runs.py:107-122](../backend/app/services/trial_runs.py#L107-L122)，[frontend/src/components/PracticeTrial.vue:34-58](../frontend/src/components/PracticeTrial.vue#L34-L58)。
- **复现步骤** 暂停隔离 Worker，使已受理任务在 85 秒后才被消费。检查 Worker 日志和 GET 状态。
- **实际行为** 隔离 Worker 恢复时记录丢弃已过期的任务。受理后 95.7 秒，恢复前后 GET 均为 QUEUED。源码的消息截止是 85 秒，读取接口在 queued_at 超 180 秒时才给出失败。
- **预期行为** 消息已无法执行时及时告知过期，延迟但仍可执行时保留排队或运行状态。
- **根本原因** 消息截止、执行超时和结果 TTL 由不同常量控制，无同一截止时间。
- **推荐修复** 使用执行开始截止与开始后运行截止两个绝对时间。Worker 以原子状态更新记录，过期读取终态化且禁止迟到覆盖。
- **回归方案** 真实 Worker 暂停后恢复，核对消息过期、GET 终态、客户端停止轮询、记录保留期。

### RC2-015 禁用的语言仍可出现在题页

- **优先级与证据** P1 · 实测
- **影响与源码** 语言能力、管理发布、正式提交/试运行。[backend/app/api/submissions.py:31-46](../backend/app/api/submissions.py#L31-L46)，[frontend/src/views/ProblemDetailView.vue:65-75](../frontend/src/views/ProblemDetailView.vue#L65-L75)，[frontend/src/views/ProblemDetailView.vue:179-186](../frontend/src/views/ProblemDetailView.vue#L179-L186)，[frontend/src/views/ContestProblemView.vue:70-82](../frontend/src/views/ContestProblemView.vue#L70-L82)，[backend/app/services/submission_service.py:183-201](../backend/app/services/submission_service.py#L183-L201)，[backend/app/services/problem_service.py:439-446](../backend/app/services/problem_service.py#L439-L446)，[backend/app/services/problem_service.py:532-541](../backend/app/services/problem_service.py#L532-L541)。
- **复现步骤** 在隔离库暂时禁用 Python 3，确认语言接口返回 enabled=false，打开 A+B 题并选择 Python 3 运行样例。结束后恢复启用。比赛和草稿发布是待补验变体。
- **实际行为** 下拉仍可选 Python 3，试运行返回 422 `LANGUAGE_NOT_ALLOWED`。比赛页经源码确认也没有完整处理 enabled。正式受理查启用语言，发布流程按启用记录计算预算。
- **预期行为** 新提交和试运行仅显示有效交集，无可用语言时明确失败。历史源码、语言环境和重判继续按绑定版本读取。
- **根本原因** 题目白名单、平台能力和 enabled 在不同层独立使用。
- **推荐修复** 统一读取与发起时的能力计算。管理发布明确区分当前支持性与历史引用，避免改变已有评测语义。
- **回归方案** 隔离 DB 切 enabled、语言列表失败、切换中失效、禁用后历史重判、Windows Java 不可选。

### RC2-016 恢复前 50 条筛完才判断能否重投

- **优先级与证据** P1 · 实测
- **影响与源码** Dispatcher、PostgreSQL、outbox。[backend/app/judge/dispatcher.py:218-235](../backend/app/judge/dispatcher.py#L218-L235)，[backend/app/judge/dispatcher.py:238-277](../backend/app/judge/dispatcher.py#L238-L277)，[backend/app/models/judge.py:154-166](../backend/app/models/judge.py#L154-L166)。
- **复现步骤** 独立真实 PostgreSQL 建 51 条 QUEUED。前 50 条有未投递事件，第 51 条只有历史已投事件且已超重投时间。连续调用实际 recover_once 三次，再把首条的 next_attempt_at 改到未来。
- **实际行为** 前三次 redelivered 都是 0。移出一个前置任务后立即重投第 51 条，序列为 1、2。租约过期扫描是另一个查询，未在该实验中复现饥饿。
- **预期行为** 符合重投条件的任务在有界扫描内最终得到机会，待投递及冷却中的任务不占满候选。
- **根本原因** LIMIT 50 早于未投递事件和最近事件年龄校验。按 ID 固定截取相同前缀。
- **推荐修复** 将可 SQL 表达的资格放在 LIMIT 前，必要时以游标扫描并度量最旧等待。保留 submission→run 锁顺序和锁后复核。
- **回归方案** 真实 PG 固定 51+ 案例、边界时间、并发 Dispatcher、broker 丢失、旧 run、单次 seq 唯一与热榜边界。

### RC2-017 长试运行占用单 Worker 的实测影响

- **优先级与证据** P2 · 待验证
- **影响与源码** Celery 队列与 go-judge 资源。[backend/app/services/trial_runs.py:88-95](../backend/app/services/trial_runs.py#L88-L95)，[backend/app/tasks/celery_app.py:19-29](../backend/app/tasks/celery_app.py#L19-L29)，[backend/app/judge/dispatcher.py:29-35](../backend/app/judge/dispatcher.py#L29-L35)，[deploy/compose.prod.yml:117-125](../deploy/compose.prod.yml#L117-L125)。
- **复现步骤** 隔离单 Worker，安排一条合法长试运行进入 RUNNING，随后提交正式评测。再测试正式任务持续到达时的试运行尾部等待。
- **实际行为** 源码确认共用 Worker，试运行 priority=9，正式任务走默认路由，prefetch=1。实际积压时延和 Redis 优先级分组未采样。
- **预期行为** 正式评测受理与排队可预期，试运行有界等待或明确拒绝，不破坏小机器单并行部署。
- **根本原因** 共享容量且运行中任务不可抢占，队列优先级不能处理已开始任务。
- **推荐修复** 先量化两个方向的 p95 和最大等待，保留单并行。根据预算选择调度顺序或受控隔离队列，避免默认增加常驻 Worker。
- **回归方案** 真实单并行混合负载、老化/过期观测、Redis 可用和故障恢复，还有 CE/RE/TLE 终态计数。

### RC2-018 题库旁路 Auth Store 清理会话

- **优先级与证据** P1 · 静态
- **影响与源码** 认证状态与过期响应。[frontend/src/views/ProblemsView.vue:91-109](../frontend/src/views/ProblemsView.vue#L91-L109)，[frontend/src/stores/auth.ts:101-110](../frontend/src/stores/auth.ts#L101-L110)，[frontend/src/stores/auth.ts:159-164](../frontend/src/stores/auth.ts#L159-L164)，[frontend/src/main.ts:19-24](../frontend/src/main.ts#L19-L24)。
- **复现步骤** 在题库个人筛选请求返回当前会话 401 时，记录 sessionGeneration，随后制造同账号重登录与旧 CSRF 响应交错。
- **实际行为** 题库直接设 user、csrfToken 和 sessionStatus，未调用 invalidateSession。它有旧请求序号/用户 ID 保护，具体同号重登竞态需补运行实验。
- **预期行为** 所有会话转换走统一入口，当前会话有效性与在途保存/写请求同时更新。
- **根本原因** Store 暴露可赋值的认证状态，页面自行重实现过期路径。
- **推荐修复** 用统一 expireSession 和只读派生状态。向异步组件暴露可比较的会话票据，覆盖同 ID 会话更换。
- **回归方案** 真实或受控 401 的旧/当前版本，B 会话保留、CSRF 单飞、旧 finally 不释放当前任务。

### RC2-019 请求生命周期和超时行为不一致

- **优先级与证据** P2 · 静态
- **影响与源码** 通用 HTTP、列表、上传与评测轮询。[frontend/src/api/http.ts:27-43](../frontend/src/api/http.ts#L27-L43)，[frontend/src/api/http.ts:88-139](../frontend/src/api/http.ts#L88-L139)，[frontend/src/components/SubmissionActivity.vue:65-99](../frontend/src/components/SubmissionActivity.vue#L65-L99)，[frontend/src/composables/runPolling.ts:25-87](../frontend/src/composables/runPolling.ts#L25-L87)，[frontend/src/views/ProblemsView.vue:72-114](../frontend/src/views/ProblemsView.vue#L72-L114)。
- **复现步骤** 通过 Playwright 延迟列表、轮询或上传响应，切路由或隐藏页，再释放旧请求。
- **实际行为** HTTP JSON 接收可选 signal 且没有显式客户端截止时间，multipart 无 signal。页面大多只忽略旧结果。部分组件已能主动 abort。实际浏览器/代理超时上限各异。
- **预期行为** 读取按所有权取消，单次操作有合适的有限截止。网络失败、取消、恢复和已受理但响应丢失有可区分提示。
- **根本原因** 暂未定义共享请求取消、截止和错误分类。
- **推荐修复** 扩展现有 HTTP 封装及关键 API。分页、轮询、上传分预算，避免为大文件统一短超时。写超时后先核对受理记录，仅安全重试。
- **回归方案** 受控延迟真实浏览器，分别覆盖挂起、导航、请求取消、网关 504、上传和已落库写超时。

### RC2-020 成功响应的无效 JSON 变成 null

- **优先级与证据** P2 · 实测
- **影响与源码** HTTP 解析与列表异常文案。[frontend/src/api/http.ts:55-85](../frontend/src/api/http.ts#L55-L85)，[frontend/src/views/ProblemsView.vue:83-114](../frontend/src/views/ProblemsView.vue#L83-L114)。
- **复现步骤** 仅在本地浏览器把题库 JSON GET 响应换为 200 HTML，观察页面并恢复真实路由后重试。
- **实际行为** 页面显示通用「网络错误」，重试后恢复。源码表明解析失败返回 null，调用方访问 data.items 才抛错。
- **预期行为** JSON 响应应有明确的协议错误，该用空响应的 204 保持原行为。
- **根本原因** JSON parse 异常吞掉，成功分支无结构判定并使用泛型断言。
- **推荐修复** 区分 204、必需 JSON 与显式可空响应。使用现有 ApiError 分类包装协议错误，保留状态与可用请求 ID。
- **回归方案** 200 HTML、坏 JSON、空内容、合法 JSON、204、401 和 5xx。浏览器验证重试及不显示过时数据。

### RC2-021 CSRF 刷新和重试使用分散

- **优先级与证据** P2 · 静态
- **影响与源码** 管理写操作、会话变化。[frontend/src/stores/auth.ts:78-98](../frontend/src/stores/auth.ts#L78-L98)，[frontend/src/views/admin/AdminProblemDetailView.vue:249-261](../frontend/src/views/admin/AdminProblemDetailView.vue#L249-L261)，[frontend/src/views/admin/AdminProblemDetailView.vue:303-315](../frontend/src/views/admin/AdminProblemDetailView.vue#L303-L315)，[frontend/src/views/admin/AdminProblemsView.vue:233-249](../frontend/src/views/admin/AdminProblemsView.vue#L233-L249)，[frontend/src/components/ProblemImportDialog.vue:70-91](../frontend/src/components/ProblemImportDialog.vue#L70-L91)。
- **复现步骤** 使用有效会话但到期的 CSRF 令牌提交管理编辑，对比题目详情、创建、批量导入。
- **实际行为** store.write 在明确 CSRF_TOKEN_INVALID 时重取一次。部分题目页调用 ensureCsrf 后直发，自行处理错码。
- **预期行为** 同一已授权动作对明确的失效错误刷新一次，并确认目标和会话归属。
- **根本原因** 早期页面绕过现有统一写入口，个别路径自行复写生命周期。
- **推荐修复** 分批迁移至受票据保护的 store.write，维持现有幂等键和一次性操作结果的语义。
- **回归方案** token 过期→403→一次刷新→成功。会话更换或二次 403 不继续重试，回滚无副作用。

### RC2-022 上传成功后测试集 ID 转为 JS Number

- **优先级与证据** P2 · 静态
- **影响与源码** 管理题目测试数据绑定、API 编号。[frontend/src/views/admin/AdminProblemDetailView.vue:370-385](../frontend/src/views/admin/AdminProblemDetailView.vue#L370-L385)，[backend/app/schemas/problem.py:246-259](../backend/app/schemas/problem.py#L246-L259)，[docs/API_CONTRACT.md:42-47](../docs/API_CONTRACT.md#L42-L47)。
- **复现步骤** 隔离构造精确 ID 9007199254740993 的上传响应，检查随后的 PATCH 负载。
- **实际行为** 前端 Number 会把该值舍入为 9007199254740992。PATCH DTO 目前声明 int。生产常见低编号不会出现，超大编号未在本轮落库操作。
- **预期行为** 绑定以正十进制字符串传输并校验 bigint 边界，历史整数客户端仍可用。
- **根本原因** 序列化约定只落实在响应，前端为匹配生成的请求类型做了 Number 转换。
- **推荐修复** 契约先明确绑定字段接受字符串/旧整数，复用 PositiveBigId，重导 OpenAPI 后删转换。无需换数据库主键。
- **回归方案** 最大 bigint、2^53+1、旧整数、0/负值/非法格式，以及真正上传→绑定→发布链路。

### RC2-023 题库返回丢失筛选与分页上下文

- **优先级与证据** P2 · 实测
- **影响与源码** 题库、Router、身份变更。[frontend/src/views/ProblemsView.vue:40-62](../frontend/src/views/ProblemsView.vue#L40-L62)，[frontend/src/views/ProblemsView.vue:116-170](../frontend/src/views/ProblemsView.vue#L116-L170)，[frontend/src/router/index.ts:144-145](../frontend/src/router/index.ts#L144-L145)。
- **复现步骤** 搜索唯一题名，点进题目再用浏览器返回。扩展到标签、多页及刷新。
- **实际行为** 已复现返回后搜索为空，URL 也没有筛选条件。页码和其他筛选同样只存在组件内，未逐一操作。
- **预期行为** Back/Forward、刷新和可分享的公开题库筛选应恢复。匿名时不得恢复本人专用筛选。
- **根本原因** 提交筛选与分页状态未写入路由。滚动行为始终回顶部。
- **推荐修复** 定义 query 编解码及非法值兜底。起始筛选、翻页、返回和身份切换围绕路由同步，保留已提交条件语义。
- **回归方案** 真实浏览器 Back/Forward、深链、分页、tag 大 ID、退出清理个人筛选，验证无重复 GET 循环。

### RC2-024 题目管理的行点击缺少键盘导航等价入口

- **优先级与证据** P3 · 静态
- **影响与源码** 管理员题库、可访问性。[frontend/src/views/admin/AdminProblemsView.vue:323-362](../frontend/src/views/admin/AdminProblemsView.vue#L323-L362)。
- **复现步骤** Admin 打开题目列表，仅用 Tab、Enter 或辅助技术，从一行进入题目详情。
- **实际行为** 标题列为纯 prop，路由由 row-click 触发。现有复选框虽可聚焦，作用是选择发布。
- **预期行为** 标题使用可聚焦链接，键盘与新标签页操作正常。勾选动作仍独立。
- **根本原因** 鼠标行点击承担了导航，DOM 无同等的真实链接。
- **推荐修复** 把标题渲染为 RouterLink，保留勾选区事件隔离并展示焦点。
- **回归方案** Playwright 只用键盘打开详情，Cmd/Ctrl+点击、手机触摸及勾选不触发导航。

### RC2-025 同目标并发恢复仍靠操作者避免

- **优先级与证据** P2 · 待验证
- **影响与源码** 备份恢复、PostgreSQL、测试数据卷。[backend/app/backup/restore.py:542-609](../backend/app/backup/restore.py#L542-L609)，[backend/app/backup/restore.py:676-746](../backend/app/backup/restore.py#L676-L746)，[docs/OPERATIONS.md:181-290](../docs/OPERATIONS.md#L181-L290)。
- **复现步骤** 建立两份隔离备份，并行启动同库同目录恢复。在写库和发布的阶段设置同步点。
- **实际行为** 本轮串行备份/恢复通过。同目标并发结果未执行。独立数据库事务和目录标记尚不能替代跨进程目标串行保护。
- **预期行为** 第二个进程明确等待或拒绝，同一尝试能重试且库、目录和状态身份一致。
- **根本原因** 恢复实现依赖每次尝试身份并校验阶段，尚无已验证的目标级互斥。
- **推荐修复** 先补并发可控实验。若确认有交错，为现有恢复目标添加锁，兼容历史状态文件并明确 --force 语义。
- **回归方案** 同备份/不同备份抢同目标、权限失败、after_database_commit、after_publish、旧状态续跑和完整原数据保全。

### RC2-026 重判批次的显式重试无法复用原幂等键

- **优先级与证据** P2 · 静态
- **影响与源码** 管理运维、批量重判与审计。[frontend/src/views/admin/AdminOpsView.vue:87-108](../frontend/src/views/admin/AdminOpsView.vue#L87-L108)，[backend/app/api/admin_ops.py:97-118](../backend/app/api/admin_ops.py#L97-L118)，[backend/app/services/ops.py:308-385](../backend/app/services/ops.py#L308-L385)。
- **复现步骤** 隔离环境让首个 POST 已受理且响应丢失，再在同一表单用相同内容点击一次。
- **实际行为** 前端每次 submitBatch 新建 UUID。后台支持同键幂等，已实测同键返回同一批次。UI 新键语义会当作新动作。
- **预期行为** 响应未知时可重试同一批次或查结果。管理员仍可明确发起独立的新一次重判。
- **根本原因** 幂等键绑定点击实例，未绑定待确认的逻辑请求和输入快照。
- **推荐修复** 借鉴正式提交的幂等重试管理，持有键直至确认终态或用户明确更换输入/开启新批次。
- **回归方案** 后端实收首请求后由浏览器断开响应，同内容重试只新增一个 generation 和一个批次。

### RC2-027 反代层变更时需复测来源 IP 归属

- **优先级与证据** P2 · 待验证
- **影响与源码** 生产 Nginx、反代与 IP 限流。[deploy/nginx/oj.conf:37-46](../deploy/nginx/oj.conf#L37-L46)，[deploy/compose.prod.yml:66-72](../deploy/compose.prod.yml#L66-L72)，[backend/app/__main__.py:21-43](../backend/app/__main__.py#L21-L43)。
- **复现步骤** 从两个受控客户端经过实际目标 TLS 反代访问，重复发码/登录到限额。对比服务识别的来源和环境配置。
- **实际行为** 隔离 TLS 栈已验证 Secure Cookie 与权限，未验证两个真实来源。内层会把直接对端作为转发来源，外层拓扑决定是否保留正确来源。
- **预期行为** 不同真实来源有各自额度，且信任范围严格限定在已配置代理地址内。
- **根本原因** 默认镜像按一层受信代理建模，上游额外终止 TLS 时需要明确代理链约定。
- **推荐修复** 先复核实际目标配置和两客户端证据。仅在确认异常后调整信任链与 Nginx 配置，保留回退文件。
- **回归方案** 隔离 2 来源、直连测试、真实代理链上线预检、旧配置兼容及不泄露原始请求凭据。
