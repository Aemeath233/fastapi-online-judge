# P7 联调、压测与交付报告

- 验收日期：2026-11-21
- 源码基线：`b88e50e`（P6-R 独立复核通过）；P7 变更以本次提交交付（父提交 `b88e50e`）
- 报告范围：A8.1 最终闭环、A8.2 压测方法、A8.3 交付模板
- 结论：**本地同源闭环、权限边界、备份恢复与队列恢复已实测通过；真实 go-judge 沙箱与 Nginx 容器运行环境本轮不可用，属于上线阻断待验项。**

> **P7-R 目标环境复验（2026-11-21，代码基线 `1f43f55`）**：以下 §1–§10 为 P7 本地交付（Windows + Vite preview）的历史记录；P7-R 在 WSL2 Linux Docker 环境的复验、R1–R4 证据与 A8.4 结果见 §11。**P7-R 部署收尾（R5–R7，2026-11-22，代码基线 `93f05ce`）见 §12；Windows 原生判题适配（2026-11-22，代码基线 `03d7c14`）见 §13；Windows 判题兼容补修（2026-11-22，代码基线 `6f63166`）见 §14；Windows 执行边界补修（2026-11-22，代码基线 `0d1853c`）见 §15；账号管理与密码恢复（2026-11-22，代码基线 `db1b216`）见 §16；A10R 管理页生命周期补修（2026-11-22，代码基线 `8a135d1`）见 §17；A10R 分页与导航恢复（2026-11-22，代码基线 `75ece9c`）见 §18；A10R 在途请求保护（2026-11-22，代码基线 `fef793a`）见 §19**；各环境与批次结果分别保留。

## 19. A10R 恢复后的在途请求保护（2026-11-22）

代码基线 `fef793a`。前序恢复逻辑允许导航失败后重新启用页面，但离页前已发出的 GET 和写请求仍可能在恢复后回填或清除新操作状态。

### 19.1 离页作废在途列表读取

`deactivate()` 现在同时递增列表请求序号并停止 loading。恢复后旧 GET：

- 成功：不更新 `items`、`total` 或 `loading`；
- 失败：不覆盖 `errorMessage` 或 `loading`；
- 之后再次搜索正常发起新请求并更新。

新增两条受控 Promise 用例。修复前旧成功结果把刻意保留的 `kept` 覆盖为 `old-result`；修复后保持 `kept`，总数保持 7，loading 为 false；旧失败不覆盖 `kept-error`。写成功按当前页码与已提交筛选刷新的既有用例继续通过。

### 19.2 pending 按操作标识清理

启用/禁用与发放凭据均在开始时分配 `opId`，`finally` 仅当 `pending.opId` 仍等于本次 `opId` 时清理。`deactivate()` 会清空 pending；恢复后同一账号同种新操作拥有新的 `opId`，旧请求结束不会释放新 pending。

用 `it.each(['status','reset'])` 对两条写路径复用同一时序：旧写发出 → 离页 → 恢复 → 同账号同种新写发出 → 旧写先结束。修复前旧 `finally` 将新 pending 清为 `null`；修复后新 pending 保留，第三次触发不再发写请求，新写完成后才释放。

### 19.3 回归

| 检查 | 结果 |
| --- | --- |
| 定向 Vitest（修复前代码 + 新用例） | **3 failed / 15 passed** |
| 定向 Vitest（修复后） | **18 passed** |
| 全量 Vitest | `pnpm test` → **13 files / 78 passed** |
| 类型与构建 | `pnpm type-check` 通过；`pnpm build` 成功（2753 modules） |

后端接口未改；A10 的 25 项账号/部署回归、§16 浏览器证据与 §17/§18 页面恢复用例继续沿用。完整 E2E、压测、故障演练与 HTTPS 留到发版候选。回退：撤销本批次提交即可。

## 18. A10R 分页与导航恢复（2026-11-22）

代码基线 `75ece9c`。补修 §17 之后独立复核发现的两项：写成功刷新丢弃第 2 页在途读取，以及导航失败后账号页仍被永久停用。

### 18.1 写成功后按已提交查询刷新

- 新增已提交搜索词 `appliedQuery`：输入框内容只有点击“搜索”后才参与查询，写成功后的刷新不会使用尚未提交的搜索词。
- 启用/禁用成功不再只作废旧读取，而是先局部更新已确认状态，再调用 `load()` 按当前页码与已提交搜索词重新读取；新请求序号会丢弃所有旧读取。
- 新增受控 Promise 用例：第 1 页禁用 POST 挂起 → 第 2 页 GET 在途 → POST 先完成 → 旧第 2 页 GET 后到。修复前页码为 2 却显示第 1 页账号（`bob`）；修复后显示第 2 页账号（`page2-user`），刷新请求使用 `page=2`、`q=undefined`，未提交的 `unsubmitted` 未被使用。同页“旧列表返回 active”回归继续通过。

### 18.2 导航失败恢复本页

- 仍由 `onBeforeRouteLeave` 调用 `deactivate()` 保护成功离页；新增 `router.afterEach` 失败回调与 `router.onError`：仅当失败后当前路由仍是 `admin-users` 时调用 `reactivate()`。
- `reactivate()` 只恢复 `active`，不改变生命周期序号、不清空 pending、不恢复凭据；已作废的确认/CSRF/迟到响应仍失效。
- 组件卸载时移除路由监听并再次 `deactivate()`。
- 新增真实 Vue Router 内存历史用例，目标路由懒加载抛错：修复前离页守卫已关闭页面，搜索请求仍为 1 次；修复后可重新搜索（第 2 次请求）并成功发起新的禁用写请求。成功导航到 `/other` 的用例确认页面卸载后不再恢复。

### 18.3 回归

| 检查 | 结果 |
| --- | --- |
| 定向 Vitest（修复前代码 + 新用例） | **3 failed / 11 passed** |
| 定向 Vitest（修复后） | **14 passed** |
| 全量 Vitest | `pnpm test` → **13 files / 74 passed** |
| 类型与构建 | `pnpm type-check` 通过；`pnpm build` 成功（2753 modules） |

后端接口未改，A10 的 25 项账号/部署回归与 §16 浏览器证据沿用。完整 E2E、压测、故障演练与 HTTPS 仍留到发版候选。回退：撤销本批次提交即可。

## 17. A10R 管理页生命周期补修（2026-11-22）

代码基线 `8a135d1`。独立复核发现管理页三处边界：首屏不自动查询、离页后待确认操作仍发写请求、旧列表覆盖写成功后的状态。仅改前端状态生命周期，账号 API、CSRF、分页与重置逻辑不变。

### 17.1 首屏自动加载

`AdminUsersView` 挂载时调用 `load()`。新增组件级用例直接挂载页面（不点搜索），断言 `listAdminUsers` 调用 1 次且展示账号；失败首屏展示“重试”入口，点击后重新查询并显示列表。

| 断言 | 修复前 | 修复后 |
| --- | --- | --- |
| 首屏列表请求次数 | 0 | 1 |
| 首屏内容 | “没有匹配的账号” | 账号行 |
| 失败重试 | 无请求、无错误 | 显示错误与重试，重试成功展示列表 |

### 17.2 离页/会话变化的写操作生命周期

`useAdminUsers` 增加页面 `active`、`lifecycleSeq` 与 `deactivate()`。组件在 `onBeforeRouteLeave`、`onBeforeUnmount`、登录态/管理员 ID/角色变化时调用；`deactivate()` 同时作废未发出的写操作、清空凭据与待处理状态。

写操作在四个节点校验管理员会话和生命周期：

1. 打开确认框前；
2. 确认返回后、真正调用 API 前；
3. `authStore.write` 获取/刷新 CSRF 后、调用 `disable`/`enable`/`reset-credentials` 前；
4. 写响应返回后，只有仍属于当前页面和原管理员会话才更新状态或展示凭据。

新增测试：确认框挂起时离页，确认后 `disableUser` 仍为 0 次；写请求已发出后离页，迟到结果不更新行状态、不显示成功提示。修复前因缺少 `deactivate` 无法通过。真实浏览器在禁用确认框打开后离页，查询目标账号仍为 `active`，未发出写请求。

### 17.3 写成功后旧列表不回退

写成功时递增列表请求序号并停止旧 loading，然后局部更新行状态；提交前启动的旧列表响应即使后到也会被丢弃。新增受控 Promise 用例：旧读返回 `active`、写已确认 `disabled`，修复前状态回退为 `active`，修复后保持 `disabled`。

### 17.4 回归与限制

| 检查 | 结果 |
| --- | --- |
| 定向 Vitest | `AdminUsersView.spec.ts` + `adminUsers.spec.ts` 修复前 **5 failed / 5 passed**，修复后 **10 passed** |
| 全量 Vitest | `pnpm test` → **13 files / 70 passed** |
| 类型与构建 | `pnpm type-check` 通过；`pnpm build` 成功（2753 modules） |
| 账号页浏览器 | 真实 Nginx + 隔离栈恢复库：首屏自动加载 **20 行**；确认框打开后离页未写请求，目标账号保持 `active`；结果 **PASS** |

后端接口与既有 20 项账号/部署回归未变，沿用 §16.4 记录。A10 的三张脱敏截图仍代表页面形态；本轮首屏加载改变不涉及敏感信息。完整 E2E、压测、故障演练与 HTTPS 仍留到发版候选。回退：撤销本批次提交即可。

## 16. 账号管理与密码恢复（2026-11-22）

代码基线 `db1b216`。本批只补浏览器操作入口，复用既有账号 API、CSRF、令牌消费与会话撤销逻辑，未改后端模型或接口。

### 16.1 管理入口

- 新增懒加载 `/admin/users`，沿用 `requiresAuth` + `requiresAdmin` 守卫和管理员导航；普通用户直开被送回首页，API 权限仍由服务端统一 404。
- 列表使用 `GET /admin/users?page&page_size&q` 与生成的 `Page_User_`、`AdminUserActionResponse`、`AdminResetCredentialsResponse` 类型；展示用户名、昵称、角色、状态、注册时间，提供搜索、清空、分页、加载、空列表和失败重试。
- 列表请求带序号，搜索/翻页后只有最新响应更新列表；用户 ID 从列表到写请求保持字符串。
- 禁用/启用走 `authStore.write`；禁用确认包含目标用户名和“所有会话立即失效”，启用提示需重新登录；当前管理员行隐藏禁用入口；同一行提交期间按钮进入 loading/禁用，成功后局部更新状态，失败保留列表并提示重试。
- 发放凭据确认后调用 `POST /admin/users/{id}/reset-credentials`；响应只在当前弹窗展示 `token` 与 `expires_at`，提供复制按钮与可手动选取的只读输入。关闭弹窗、离页、组件卸载或管理员会话失效时清空凭据并递增凭据序号，迟到响应不会重新展示；关闭后页面内不再保留 token。凭据不写入 URL、localStorage/sessionStorage 或日志。

### 16.2 用户重置入口

- 登录页新增“使用重置凭据”入口；新增公开 `/reset-password`，表单校验凭据 16–256 字符、新密码 8–128 字符，确认密码仅在前端比较，密码保留原始字符（不 trim）。
- 通过 `authStore.write` 获取/刷新 CSRF 后调用 `POST /auth/reset-password/complete`；提交期间防重复。422 显示服务端“重置凭据无效或已过期”，网络错误统一提示，错误信息不回显凭据或密码。
- 204 后清空敏感表单，调用 `invalidateSession` 作废在途恢复与 CSRF、清空 Pinia 用户，再跳转登录页。后端继续负责一次性令牌、全部会话撤销与禁用账号登录限制。

### 16.3 路由与同源入口

- `/admin/users` 沿用 Nginx `/admin` 前缀；`/reset-password` 加入有限 SPA 前缀列表，未知静态路径仍 404，`/api/` 继续反代。
- 真实 Nginx 1.27-alpine 挂载新 `frontend/dist` 与 `deploy/nginx/oj.conf`，`nginx -t` 通过；`/login`、`/reset-password`、`/admin/users` 直开/刷新 200，`/definitely-unknown` 404，`/api/v1/health/live` 200。

### 16.4 实测与证据

| 检查 | 结果 |
| --- | --- |
| 前端 Vitest | `pnpm test` → **12 files / 65 passed**，新增 adminUsers composable 5 项、重置页 3 项、auth store 重置清理 1 项 |
| 类型与构建 | `pnpm type-check` 通过；`pnpm build` 成功（Vite 8.3.6，2753 modules） |
| 部署入口 | `pytest tests_unit/test_deploy_entrypoints.py` → **5 passed** |
| 后端账号回归 | `pytest tests/test_admin_accounts.py tests/test_p1_remediation.py` → **20 passed，5.79 s** |
| 同源浏览器 | 真实 Nginx + 既有隔离栈恢复库；Playwright Chrome 三个独立上下文走通，结果 **PASS** |

浏览器走查顺序：登录页“使用重置凭据”入口可点击进入 `/reset-password` → 用户登录并打开个人页 → 管理员直开 `/admin/users` 搜索目标 → 当前管理员行无禁用入口 → 禁用后用户旧会话被重定向登录 → 启用后旧密码重新登录 → 发放凭据并确认仅弹窗展示、关闭后清除 → 独立匿名会话在 `/reset-password` 完成重置 → 刚登录的旧会话失效 → 旧密码失败/新密码成功 → 已用凭据重放返回 422 → 普通用户无“用户管理”入口且直开被送回首页 → 两个新增 URL 刷新可用、未知静态路径 404。

脱敏截图：[管理员账号列表](evidence/a10/admin-users.png)、[重置密码页](evidence/a10/reset-password.png)、[新密码登录后的个人页](evidence/a10/user-profile.png)。截图不含凭据、密码或会话令牌。

### 16.5 限制

- 本批不含角色变更、独立“撤销会话”按钮和邮件找回；管理员只能发放凭据并由用户自行完成重置。
- 完整 E2E、全量回归、压测、故障演练与 HTTPS 验证留到发版候选提交；浏览器走查使用既有隔离验收栈和临时测试账号，走查后已清理。
- 回退：撤销本批次提交即可；无数据库迁移、无后端接口变更。

## 15. Windows 执行边界补修（2026-11-22）

代码基线 `0d1853c`。本批修复两项 Windows 运行阶段边界：含空格解释器路径的命令引用，以及无用途的 stderr 下载中断 stdout 判定。

### 15.1 解释器路径含空格

Windows 运行前缀原为 `cmd.exe /d /s /c`。`/S` 会剥掉命令首尾引号；解释器路径含空格时，go-judge 为参数添加的引号正好被剥掉，shell 将 `C:\Temp\oj judge space\...` 拆成 `C:\Temp\oj` 等片段。真机探针结果：

| 前缀 | go-judge 结果 | stderr |
| --- | --- | --- |
| `cmd /d /s /c` | Nonzero Exit Status（1） | `'C:\Temp\oj' is not recognized...` |
| `cmd /d /c` | Accepted（0） | 空；stdout 为完整的 `sys.executable` 路径 |

修复为 `cmd /d /c`，继续保留独立 argv（解释器、脚本、`>`、`2>`、输出文件名），由 go-judge 负责参数引用与原始字节缓存。真实 Windows Worker 使用 `C:\Temp\oj judge space\vpy\Scripts\python.exe`：

```powershell
$env:OJ_JUDGE_PLATFORM="windows"
$env:OJ_WINDOWS_JUDGE="1"
$env:OJ_WINDOWS_PYTHON="C:\Temp\oj judge space\vpy\Scripts\python.exe"
$env:JUDGE_URL="http://127.0.0.1:5055"
$env:JUDGE_AUTH_TOKEN="win-judge-token"
pytest tests/test_judge_windows.py -q -s
```

`space-python` 用例让程序输出 `sys.executable`，答案文件写入同一含空格路径，只有实际使用该解释器才能 AC：**FINISHED/AC，attempt 1，31 ms，20,951,040 B**。同批 Windows 测试 **3 passed，20.34 s**，Python/C++、CE/TLE、非 UTF-8 exact、空输出、OLE 与缓存清理均通过。

### 15.2 stderr 只清理不下载

Windows 运行结果中 stderr 不参与判定，原实现仍调用 `download_file(err_id)` 以触发清理；下载异常会中断已成功的 stdout 比较。修复后只下载 stdout，stderr 缓存 ID 由 `finally` 删除。

新增 `test_windows_downloads_only_stdout_and_deletes_stderr_cache`：替身返回 `Accepted`、正确 stdout 与 stderr 缓存 ID；下载 stderr 即抛 `JudgeProtocolError`。断言结果仍为 **AC**，下载列表仅 `out-1`，删除集合为 `err-1`、`input-1`、`out-1`。编译诊断仍沿用原 `files` 路径，不受影响。

### 15.3 回归与限制

- `tests_unit` **49 passed**；判题/Worker 定向 **37 passed、1 skipped**；真实 Linux AC 冒烟 **1 passed，2.06 s**；Ruff、`ruff format --check`、mypy 通过。
- 启动方式不变：`OJ_WINDOWS_PYTHON` 可包含空格，无需 8.3 短路径；其余环境变量、go-judge 启动命令与判题流程沿用 §13/§14。
- Windows 仍无 cgroup/ulimit，`copyOutMax` 不阻止进程继续写盘，隔离强度弱于 Linux；完整 E2E、压测与故障演练留到发版候选提交。
- 回退：撤销本批次提交即可；无数据库迁移、无部署拓扑变更。

## 14. Windows 判题兼容补修（2026-11-22）

代码基线 `6f63166`（父提交 `03d7c14`）。本批修复独立复核发现的三处问题：平台配置未读取 `.env`、Linux 按语言名覆盖历史语言命令、Windows `files` 字符串破坏非 UTF-8 输出。A8.6/§13 保留原始交付记录；其中 Windows 输出收集方式已被 §14.3 替代。

### 14.1 平台与工具链配置

- `Settings` 新增 `oj_judge_platform`（默认 `linux`，空值回落 `linux`）、`oj_windows_gpp`、`oj_windows_python`；`backend/.env` 与进程环境均可配置，进程环境优先。
- 平台不再按 Worker 所在操作系统推断：Windows Worker 连接 WSL2 Linux 判题服务时默认走 Linux；Windows 原生判题必须显式 `OJ_JUDGE_PLATFORM=windows`。
- Windows 工具链路径进入平台配置：`OJ_WINDOWS_GPP` 同时决定编译命令与子进程 `PATH`，`OJ_WINDOWS_PYTHON` 决定 Python 编译/运行解释器。

| 验证 | 结果 |
| --- | --- |
| 默认平台 + Windows Worker → 真实 Linux 沙箱 | `test_real_default_platform_worker_uses_linux_judge` **1 passed，5.25 s**，最终 **AC** |
| 临时 `backend/.env` 驱动 Windows 模式 | `OJ_JUDGE_PLATFORM=windows`、工具路径、`JUDGE_URL/TOKEN` 全部写入 `.env`，原始字节测试 **1 passed，8.21 s** |
| 进程环境覆盖 `.env` | `.env` 为 `windows`、进程环境为 `linux`，`get_execution_profile()` 输出 `linux` |
| 单测 | 默认值、仅 `.env`、进程覆盖、两个工具路径与空值回落均覆盖 |

### 14.2 Linux 按提交绑定语言配置执行

Linux 不再按 `language_key` 使用内置命令；`language_spec` 直接读取提交关联 `language_profile_id` 的 `source_filename`、`artifact_name`、`compile_argv`、`run_argv`。Linux 平台配置只负责 `/w` 环境、shell/ulimit 与输出收集，运行阶段把产物落到 `/w/<artifact_name>`。Windows 开发配置仍保留 C++17/Python 平台专用命令，未知语言回退数据库。

定向单测使用同一 `cpp17` 键的两份不同配置（不同源码名、产物名、优化参数与运行参数），逐项断言 Worker 实际请求：

- 编译 `args` 与 `copyIn` 源码名、`copyOutCached` 产物名均来自当前绑定配置；
- 运行 `copyIn` 落位为 `/w/<artifact_name>`，`args` 保留原运行参数；
- 旧实现会按 `cpp17` 覆盖为 `main.cpp`/`main`，该测试在旧实现上失败。

真实 Linux 冒烟使用现有 `fastapi-oj-judge:1.14.0`：C++ AC 编译一次、两个测试点复用、缓存清理，Python AC，合计 **2 passed，2.61 s**。

### 14.3 Windows 原始字节输出

Windows go-judge 的 `files` 收集器返回 JSON 字符串，非 UTF-8 字节会被替换为 `efbfbd`。本批改为：

1. 运行命令前置 `C:\Windows\System32\cmd.exe /d /s /c`，命令参数与 `>` / `2>` 作为独立 argv 传入；
2. stdout/stderr 重定向到任务临时文件 `__oj_stdout.bin`、`__oj_stderr.bin`；
3. 请求保留 3 个标准句柄（stdin + stdout/stderr 收集器，Windows 沙箱要求 `len(files)==3`），并用 `copyOutCached` 取回两个文件；
4. 通过 `GoJudgeClient.download_file` 读取原始 bytes 后交给比较器；stderr 仅下载以触发缓存清理。

输出上限保留：`copyOutMax` 防止超大缓存，下载后按实际字节长度判定 OLE；`CopyOutSizeExceeded` 或 `Output Limit Exceeded` 映射 OLE；`Accepted` 且缺少 stdout 文件映射 `JUDGE_OUTPUT_MISSING`，合法的零字节文件不被误判。

真实 Windows Worker 测试（Windows 10 19044、go-judge v1.14.0、MinGW g++ 15.2.0）**2 passed，15.22 s**：

| 用例 | 输出 | 期望答案 | 结果 |
| --- | --- | --- | --- |
| ff-ac | 单字节 `ff` | `ff` | **AC** |
| fe-wa | 单字节 `fe` | `ff` | **WA** |
| ff-limit-ac | 1024 字节 `ff` | 1024 字节 `ff`（输出上限 1024） | **AC** |
| ff-overflow | 1025 字节 `ff` | 1024 字节 `ff` | **OLE** |
| empty-ac | 空 | 空 | **AC** |

同一测试在结束后等待并断言 go-judge `list_files()` 为空；编译产物、输入文件、stdout/stderr 缓存均由本次任务清理。基础 Python AC/C++17 AC/Python CE/Python TLE 也随同复跑通过。

### 14.4 回归与限制

- `tests_unit` **48 passed**；判题/Worker 定向 `test_judge_units.py`、`test_judge_budget.py`、`test_p5_worker.py` **37 passed、1 skipped**；Ruff、`ruff format --check`、mypy 通过。
- Windows 无 cgroup/ulimit；`copyOutMax` 只限制缓存取回，不阻止进程在沙箱临时目录继续写盘，隔离与资源计量强度仍弱于 Linux 容器，只用于本机开发/验收。
- 本批未重复完整 E2E、全量压测与故障演练，按计划留到发版候选提交集中执行；Windows 侧未纳入 MLE/RE 的 Worker 集成用例。
- 回退：撤销本批次提交即可；无数据库迁移、无部署拓扑变更。删除 `OJ_JUDGE_PLATFORM` 或设为 `linux` 即恢复默认 Linux 行为。

## 13. Windows 原生判题适配（2026-11-22）

代码基线 `03d7c14`。复用既有 `GoJudgeClient` 与 Worker 判题主流程，把编译/运行命令、工作路径、环境变量、产物名、输出收集与平台输出限制集中到 `backend/app/judge/execution.py` 的 Linux/Windows 两套 `ExecutionProfile`，由 `OJ_JUDGE_PLATFORM` 或 `sys.platform` 选择。本批次只做 Windows 代表性用例与 Linux 回归冒烟；完整 E2E、压测与故障演练留到发版候选版本。

### 13.1 两种执行配置

| 项目 | Linux（生产/验收默认） | Windows 原生 |
| --- | --- | --- |
| 选择方式 | 非 Windows 默认；或 `OJ_JUDGE_PLATFORM=linux` | Windows 默认；或 `OJ_JUDGE_PLATFORM=windows` |
| 沙箱 | `fastapi-oj-judge:1.14.0`（privileged + cgroup） | go-judge v1.14.0 Windows amd64 exe |
| 工作路径 | `/w` | go-judge 临时工作目录，相对文件名 |
| C++ 编译 | `/usr/bin/g++ main.cpp -std=c++17 -O2 -pipe -o main` | `<g++> main.cpp -std=c++17 -O2 -pipe -o main.exe` |
| Python 编译 | `/usr/bin/python3 -m py_compile main.py` | `<python> -m py_compile main.py` |
| 运行 | `/bin/sh -c 'ulimit -f ...; exec "$0" "$@" >/w/.out 2>/w/.err'` | 直接 `main.exe` / `python main.py` |
| 环境 | `PATH=/usr/bin:/bin`、`HOME=/tmp` | g++ 目录 + `System32` + `Windows` 的 `PATH`、`SystemRoot`、`PYTHONIOENCODING=utf-8`、`PYTHONUNBUFFERED=1` |
| 产物 | `main`，`copyOutCached` | `main.exe`，`copyIn` 相对文件名 |
| 输出收集 | `copyOutCached` 下载 `.out`/`.err` 原始字节，`ulimit -f` + `copyOutMax` 限制 | `files` 直接收集 stdout/stderr，`files.max` 限制 |
| 资源限制 | cgroup + go-judge 限制 | go-judge Windows 原生限制，无 cgroup/ulimit |

未知语言仍回退数据库 `language_profiles` 中的 Linux 命令与产物名。`runner.py` 只按 `output_mode` 分派：Linux 走 `copy_out`，Windows 走 `files`。

### 13.2 Windows 实测

环境：Windows 10 `10.0.19044`；后端 venv Python 3.12.13；MinGW-w64 `g++.exe` 15.2.0；go-judge v1.14.0 windows/amd64，exe 21,793,280 B，SHA256 `3418c7eca63e26b2ce1de82e79f888311040eaeb26a72ade4fa8a8b9d30b5bd2`；测试库/Redis 使用隔离的 `fastapi-oj-test`（15432/16379）。

```powershell
C:\Temp\oj_win_judge\go-judge.exe -http-addr 127.0.0.1:5055 `
  -auth-token win-judge-token -parallelism 2
$env:OJ_WINDOWS_JUDGE="1"
$env:JUDGE_URL="http://127.0.0.1:5055"
$env:JUDGE_AUTH_TOKEN="win-judge-token"
$env:OJ_JUDGE_PLATFORM="windows"
cd backend
.\.venv\Scripts\python.exe -m pytest tests/test_judge_windows.py -q -s
```

结果：**1 passed，8.58 s**。每个用例都经 API 提交 → outbox → Dispatcher → Celery `oj.judge_run` → 独立 Worker 子进程 → 真实 Windows go-judge：

| 用例 | 语言 | 结果 | attempts | max cpu | max memory | 说明 |
| --- | --- | --- | --- | --- | --- | --- |
| python-ac | python3 | AC | 1 | 31 ms | 17,006,592 B | 读取 stdin、输出比较通过 |
| cpp-ac | cpp17 | AC | 1 | 16 ms | 9,318,400 B | MinGW 编译 `main.exe`，相对路径运行 |
| python-ce | python3 | CE | 1 | 0 | 0 | `py_compile` 返回 `SyntaxError: '(' was never closed`，日志落库 |
| python-tle | python3 | TLE | 1 | 1,031 ms | 17,211,392 B | 1000 ms CPU 上限生效，无输出挂起 |

额外探针确认：Windows `files.stdout.max=1024` 时返回 `Output Limit Exceeded` + `CollectSizeExceeded`；空 stdout 也返回 `files.stdout=""`，因此实现按 `files.max`/状态判 OLE，并在 `Accepted` 但缺少 stdout 时报 `JUDGE_OUTPUT_MISSING`。

### 13.3 Linux 镜像回归冒烟

仍使用现有 Linux 判题镜像 `fastapi-oj-judge:1.14.0`（`/version` 返回 `os=linux`、`buildVersion=v1.14.0`）。临时把隔离栈判题端口映射到 `127.0.0.1:15050`，在测试进程显式设置 `OJ_JUDGE_PLATFORM=linux`，编译与运行全部发生在 Linux 判题容器内：

```powershell
$env:OJ_REAL_JUDGE="1"
$env:JUDGE_URL="http://127.0.0.1:15050"
$env:JUDGE_AUTH_TOKEN="p7r-close-token"
$env:OJ_JUDGE_PLATFORM="linux"
.\.venv\Scripts\python.exe -m pytest `
  tests/test_judge_real.py::test_real_compile_once_and_cache_cleanup -q
```

结果：**1 passed，2.43 s**。C++ AC 编译一次、两个测试点复用产物，结束后沙箱缓存为空；另跑 Python AC（`test_real_python_verdict_table` 的 AC 用例）**1 passed，1.79 s**。

### 13.4 回归与限制

- 新增 `tests_unit/test_judge_execution.py` 覆盖两套配置、未知语言回退与平台覆盖；`tests_unit` 45 passed。
- 判题/Worker 定向回归 `tests/test_judge_units.py tests/test_judge_budget.py tests/test_p5_worker.py` → **37 passed、1 skipped**；Ruff、`ruff format --check`、mypy 通过。
- `tests/test_judge_windows.py` 在非 Windows 或未设置 `OJ_WINDOWS_JUDGE=1` 时跳过，不影响 Linux 回归。
- Windows 无 cgroup/ulimit，隔离与资源计量强度弱于 Linux 容器，仅用于本机开发/验收；Linux 镜像仍是生产路径。
- 本批未重复完整 E2E、全量压测与故障演练；Windows 侧未覆盖 MLE/RE/OLE 的 Worker 集成用例，相关行为来自定向探针与既有 Linux 证据。
- 回退：撤销本批次提交即可；无数据库迁移、无部署配置变更。仅在需要显式平台覆盖时使用 `OJ_JUDGE_PLATFORM`，删除该变量即恢复按运行环境自动选择。

## 12. P7-R 部署收尾（R5–R7，2026-11-22）

代码基线 `93f05ce`。使用独立 Compose 项目 `fastapi-oj-close`（子网 `172.31.0.0/24`、Nginx `172.31.0.10`、入口 `18081`、独立 PostgreSQL/Redis/卷），保留并继续运行旧项目 `fastapi-oj`。隔离栈的 PostgreSQL 密码为含 `@` 与 `%` 的虚构占位密码（报告不记录明文）。

### 12.1 R5 恢复数据跨容器重建

| 步骤 | 实测结果 |
| --- | --- |
| 备份来源 | 旧栈 `/data/backups/p7r-target`（`db.dump` 755,836 B、`testdata.tar.gz` 840 B）复制到隔离栈 `fastapi-oj-close_backups` |
| 创建恢复库 | 隔离 PostgreSQL 内 `createdb -U oj oj_restored` |
| 恢复 | `python -m app.backup restore --target-test-data-dir /data/testdata/restored` → **0.77 s**，users=127、problems=1003、submissions=10627、contests=1、suites=2、cases=3、verified_files=6 |
| 持久目录 | 文件位于卷内 `/data/testdata/restored/content/<hash>/...`，API 与 Worker 均挂载 `fastapi-oj-close_testdata:/data/testdata` |
| 测试点核对 | suite 1 case 001：`001.in` 4 B / SHA256 `f251ddc1…f4f14a`，`001.out` 2 B / SHA256 `1121cfcc…302a2`；suite 2 case 001：`001.in` 4 B / SHA256 `337b794c…f6e81`，均与恢复库 `test_cases` 记录一致 |
| 容器 ID（切换前） | backend `14a89023cb08…e5a7`，worker `071d6d4ccbe5…d21aaa` |
| 切换配置 | `POSTGRES_DB=oj_restored`、`TEST_DATA_DIR=/data/testdata/restored`；同一 Compose 文件 `up -d --force-recreate migrate backend worker dispatcher` |
| 容器 ID（切换后） | backend `e6417d7c1f2c…c395`，worker `a8a365934786…2c13`；migrate 对恢复库为 no-op，backend healthy |
| 挂载权限 | API：`fastapi-oj-close_testdata:/data/testdata:true`；Worker：`fastapi-oj-close_testdata:/data/testdata:false`（只读） |
| 历史重判 | 经 Nginx/API 对提交 #1 发起重判：previous generation 2 → generation 3（run 10629），轮询 `current_run` 与 `effective_run` 均为 **AC** |

### 12.2 R6 数据库凭据与连接配置

- 应用默认由 `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_HOST` / `POSTGRES_PORT` / `POSTGRES_DB` 构造连接串，使用 SQLAlchemy `URL.create` 编码：含 `@`/`%` 的占位密码生成 `postgresql+psycopg://oj:***@postgres:5432/oj`，`make_url` 可解码回原始密码。
- 显式 `DATABASE_URL` 优先；用编码后的 URL 在隔离栈执行连接检查，返回 `current_database()=oj`，脱敏输出为 `postgresql+psycopg://oj:***@postgres:5432/oj`。
- Alembic 在线迁移前将 `%` 转义为 `%%`；隔离空库成功应用 `0001` → `0005_ops`，migrate 退出 0；API `health/ready` 200。
- Worker 使用同一连接配置完成真实 go-judge 判题：提交 #1 `FINISHED/AC`，generation 1。
- 备份连接检查：`python -m app.backup create --stamp r6-check` → 0.22 s，suites=1、cases=2、verified_files=4，输出仅含 `postgres:5432/oj`。
- 开发/显式连接串兼容：`DATABASE_URL` 显式设置时不再读取 `POSTGRES_*` 组件；新增单元测试覆盖编码、优先级与 Alembic 百分号转义。

### 12.3 R7 Docker 构建上下文

- `.dockerignore` 覆盖任意层级 `.env`、`.env.local`、`.env.*`（含 `frontend/.env.production`、`deploy/.env.prod`）；样例 `deploy/.env.prod.example` 仍由 Git 跟踪，但不进入镜像。
- 在工作区放入虚构 `frontend/.env.production` 与 `frontend/.env.staging` 后，探针 Dockerfile 构建返回 `CopyIgnoredFile ... excluded by .dockerignore` 与 `failed to compute cache key ... not found`，证明文件无法复制。
- 虚构文件存在时重建生产镜像：上下文后端 **616.89 kB**、前端 **516.64 kB**；前后端镜像均按冻结锁文件构建成功。最终镜像 ID：backend `0813ec32a68f`、frontend `72d322ace356`、judge `025435e36cfb`。

### 12.4 回归与剩余限制

- 相关定向：WSL2 Linux venv `pytest -q tests_unit tests/test_submissions.py tests/test_auth.py` → **92 passed，14.98 s**；新增 URL 单测 3 项与部署入口静态断言通过。
- 后端全量：WSL2 Linux venv `pytest -q tests tests_unit` → **329 passed、51 skipped，85.53 s**；skip 为 27 项真实沙箱（未设 `OJ_REAL_JUDGE`）与 24 项需 PostgreSQL 客户端工具的备份脚本用例。Ruff、格式 109 文件、mypy 74 源文件、`uv lock --check` 通过；前端 `pnpm test` 56 passed、`pnpm type-check` 通过，生产构建已在 R7 完成。
- 本轮不重复全量 E2E、全量压测与故障演练；按发版计划在候选提交集中执行。既有 Nginx 路由矩阵、真实沙箱与容量报告继续作为 `93f05ce` 证据。
- 剩余限制：R5 验收栈与旧栈共用 WSL2 单机；恢复目标使用测试数据卷子目录，切换/回退需显式修改 `POSTGRES_DB` 与 `TEST_DATA_DIR`；显式 `DATABASE_URL` 里的保留字符仍需人工 percent-encode；HTTPS 与 100 并发容量未在本轮复测。

### 12.5 定向独立验收

2026-11-22 复核 `03d7c14`。现有两套栈的 API 就绪检查均为 200。隔离栈 API 与 Worker 读取同一恢复库，均通过 6 个测试文件的字节数与 SHA256 核对。新建只读容器也能从原卷读取恢复目录。提交 #1 当前与有效结果均为 generation 3 AC，保留字符凭据连接成功。虚构环境文件被 Docker 排除。后端纯逻辑 **41 passed**，Ruff、格式与 mypy 通过。

A8.5 定向验收通过。交付方的重建后判题与构建证据保留，完整发版复验待执行。

## 11. P7-R 目标环境复验（2026-11-21）

### 11.1 环境、镜像与启动

| 项目 | 实测值 |
| --- | --- |
| 运行环境 | WSL2 Ubuntu 24.04.1；内核 `6.18.58.1-microsoft-standard-WSL2`；cgroup v2（`cpuset cpu io memory hugetlb pids rdma`）；16 vCPU / 1.9 GiB 内存（`.wslconfig memory=2GB`） |
| Docker / Compose | Docker Engine 29.9.3（overlayfs，cgroup=systemd）；Compose v5.7.0 |
| Compose 项目 | `fastapi-oj`，空命名卷 `pgdata`/`redisdata`/`testdata`/`backups`；入口 `0.0.0.0:8080` |
| PostgreSQL | 17.11（`postgres:17`，镜像 `748a18a54d38`） |
| Redis | 7.4.12（`redis:7`，镜像 `2e3eb11462c4`） |
| go-judge | v1.14.0（Go 1.27.3；`fastapi-oj-judge:1.14.0`，镜像 `b74dbb187e25`；privileged + host cgroup） |
| 后端镜像 | `fastapi-oj-backend:p7r`，镜像 ID `4e4da4742fa2`；Python 3.12.16；锁文件 `backend/uv.lock` |
| 前端镜像 | `fastapi-oj-frontend:p7r`，镜像 ID `11aa45b1ca31`；Node 22-alpine + pnpm 10.34.7 构建，Nginx 1.27-alpine |
| 数据规模 | 127 用户（含 120 个压测账号）、1,003 题、10,627 条提交；1 场比赛、2 个测试集 / 3 个测试点 |

README 的实际命令：

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod config --quiet   # 通过
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod up -d --build    # 空卷首次启动
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod ps               # migrate Exited(0)，backend healthy，worker/nginx/dispatcher Up
```

`migrate` 日志依次执行 `0001_initial_accounts` → `0005_ops` 后以 0 退出；backend 通过 `/api/v1/health/ready` 后 Dispatcher/Worker/Nginx 才启动。同源入口的 `/api/v1/problems` 在迁移完成后返回 200。

### 11.2 R1 同源入口 SPA 路由

- 生产镜像 `docker run --rm fastapi-oj-frontend:p7r nginx -t` → `syntax is ok` / `test is successful`。
- `tests_unit/test_deploy_entrypoints.py` 5 项通过：Nginx 回退前缀与 `frontend/src/router/index.ts` 逐项一致（problems、submissions、rankings、contests、profile、users、admin、login、register、settings），保留 `/api/` 反代、静态 404 和私有测试数据不可达约束。
- 真实 Nginx 路由矩阵（同源 `http://localhost:8080`）：

| 路径 | 结果 |
| --- | --- |
| `/`、`/problems`、`/problems/a-plus-b`、`/submissions`、`/submissions/1`、`/rankings`、`/contests`、`/contests/1`、`/contests/1/problems/A`、`/contests/1/standings`、`/contests/1/submissions`、`/contests/1/submissions/1`、`/profile`、`/users/r3b1`、`/admin/ops`、`/admin/problems`、`/login`、`/register`、`/settings` | 全部 200 |
| `/api/v1/health/ready`、`/api/v1/health/live`、`/api/v1/problems` | 200 |
| `/api/v1/nope`、`/unknown`、`/data/testdata/manifest.json`、`/testdata/manifest.json`、`/assets/nope.js` | 404 |
| 已发布静态资源 `/assets/index-CahyE4jm.js`、`/assets/index-C8UnkIYm.css` 等 | 200 |
| 穿越探测 `/assets/../index.html`、`/%2e%2e/`、`/..%2fbackend/.env`、`/users/..%2fadmin/ops` | 404（后两者为 P7-R 新增 `%2f` 分隔符拦截） |

- 浏览器（Playwright + Chromium）直接打开并刷新：提交列表、提交详情、练习榜、个人页、公开用户页、比赛列表、比赛详情、比赛榜；页面标记与真实 API 数据均正常。比赛提交详情通过提交跳转与路由矩阵核对。
- 私有题 `/problems/p7r-private` 匿名访问显示“题目不存在或未发布”，无测试数据公开路由。

### 11.3 R2 迁移完成后放行入口

| 场景 | 结果 |
| --- | --- |
| 空卷从零启动 | `migrate` 执行 5 个迁移并退出 0；backend healthy 后 Dispatcher/Worker/Nginx 启动；同源 `/api/v1/problems` 200 |
| 迁移失败阻断 | 覆盖 `migrate.DATABASE_URL=...@127.0.0.1:1/oj_prod`：`migrate` Exited(1)；Compose 明确输出 backend/worker/dispatcher/nginx `not started: condition "service_completed_successfully" ... not met`；PostgreSQL/Redis 健康但业务入口未启动 |
| 修复后重试 | 同一项目去掉故障覆盖执行 `up -d`：migrate 重新创建并退出 0，backend healthy，worker/nginx/dispatcher 启动 |
| 旧库升级 | 隔离库 `oj_upgrade` 先升至 `0004_contests`，写入 1 用户 / 1 题 / 1 版本 / 1 提交 / 1 个 QUEUED run / 1 个 outbox；执行 `alembic upgrade head` 应用 `0005_ops`，计数仍为 1/1/1/1/1，run 仍为 QUEUED，新表 `rejudge_batches`、`rejudge_batch_items` 存在 |
| 应用重启保留数据 | `docker compose down`（保留卷）后 `up -d`：migrate 为 no-op，数据与账号保留，`/api/v1/problems` 200 |

README 已补齐从零启动、升级、管理员初始化、迁移失败重试与迁移日志查看步骤。

### 11.4 R3 受信代理与 IP 限流

两个独立来源为 Compose 默认网络上的固定地址 `172.28.0.20`（A）与 `172.28.0.21`（B），请求经真实 Nginx；API 的 `FORWARDED_ALLOW_IPS=172.28.0.10` 只信任固定地址的 Nginx，Nginx 用 `$remote_addr` 重建 `X-Forwarded-For`。

| 检查 | 结果 |
| --- | --- |
| 注册 IP 配额（A） | 前 5 次 201；第 6 次 429，`Retry-After: 3419` |
| 注册 IP 配额（B） | 第 1 次 201，登录 200（与 A 独立） |
| 登录 IP 配额（A） | 10 次失败登录均 401；第 11 次 429，`Retry-After: 60` |
| 自带转发头 | A 每次携带不同的 `X-Forwarded-For: 203.0.113.1..11` 与 `198.51.100.77`，仍按同一来源计数并触发 429 |
| 开发直连 | `forwarded_allow_ips` 默认空串；`tests/test_p1_remediation.py::test_forwarded_headers_ignored_unless_proxy_trusted` 通过 |
| 外层 TLS | 本轮入口为 HTTP，未实测 `Secure` Cookie；README 已记录外层 TLS 时的真实代理链与信任范围 |

### 11.5 R4 生产凭据与构建上下文

- `git check-ignore -v --no-index deploy/.env.prod` → `.gitignore:19:deploy/.env.prod`；`deploy/.env.prod.example` 可追踪。仓库只提交样例，验收使用占位凭据。
- 根 `.dockerignore` 排除 `.git`、`**/.env`、`deploy/.env.prod*`、`**/node_modules`、`**/.venv`、`**/__pycache__`、`**/dist`、`backend/data`、`**/backups`、`**/*.log`、`backend/tests`、`backend/tests_unit`、`docs` 等。
- 工作区已存在 `frontend/node_modules` 与本机缓存时构建：BuildKit 实际传输上下文后端 **615.50 kB**、前端 **516.60 kB**；镜像内执行 `uv sync --frozen --no-dev` / `pnpm install --frozen-lockfile`，最终前端镜像只含 Nginx 与 `dist`，不含宿主 `node_modules`。
- 构建暴露并修复两处生产缺陷：`kombu 5.7.0` 的 Redis transport 导入 `packaging.version` 但未在基础依赖声明，`--no-dev` 镜像导致 Worker 启动 `ModuleNotFoundError`；生产镜像缺少 `pg_dump/pg_restore/psql`，容器内备份不可用。已分别加入 `packaging==26.3` 与 `postgresql-client`，重建后 Worker 正常启动、备份恢复可用。
- `docker compose config --quiet` 通过；报告只保留镜像 ID、版本与非敏感配置。

### 11.6 目标环境浏览器闭环与真实判题

Playwright + Chromium 经真实 Nginx（`http://localhost:8080`）：

| 角色 | 操作与结果 |
| --- | --- |
| 普通用户 `r3b1` | 登录成功；Cookie `oj_session` 为 `HttpOnly; SameSite=Lax; Path=/; Secure=false`（HTTP）；无 CSRF 写请求返回 403 `CSRF_TOKEN_MISSING`；普通用户 `/api/v1/admin/overview` 返回 404 并跳离 `/admin/ops` |
| 普通用户练习 | 打开 `/problems/a-plus-b` 提交默认 C++ A+B → 提交 #1；详情轮询到“通过”（AC） |
| 比赛 | `/contests/1` 报名成功；打开题 A 提交 → 比赛提交 #2 AC；`/contests/1/standings` 刷新后显示 `r3b1` |
| 管理员 | 登录后新建公开题 `p7r-target-build`（题目 #3），填写题面，上传含 `manifest.json + tests/001.in|out` 的 ZIP（校验通过并自动绑定），保存草稿并发布；`/admin/ops` 对提交 #1 提批重判，generation 2、AC，详情页显示“通过” |
| 权限 | 私有题匿名 404；管理接口对普通用户 404；无 CSRF 403；r3b1 本人源码 200、他人提交源码 404；比赛提交详情按本人/比赛权限访问 |

真实判题测试（目标栈的 `fastapi-oj-judge:1.14.0` 容器 + 测试 PostgreSQL/Redis）：

```text
OJ_REAL_JUDGE=1 pytest -q tests/test_judge_real.py
→ 25 passed in 36.49s
OJ_REAL_JUDGE=1 pytest -q tests/test_p5_worker.py
→ 2 passed in 5.53s
```

### 11.7 A8 压测复验

**受理与业务写入**（默认限额，Worker 暂停）：

- 120 个账号 × 5 次，间隔 6 秒，起始错开 0.05 秒：600 次请求在 **29.99 s** 内完成，**600 × 202**，实际 **20.01 次/秒**，0 × 429、0 × 5xx。
- 每次使用独立 `Idempotency-Key`；受理前后数据库：submissions `10002 → 10602`（+600）、judge_runs `10003 → 10603`（+600）、outbox_events `3 → 603`（+600）；600 个 run 为 `QUEUED`，Celery 队列长度 600。
- 恢复 Worker 后 600 条全部 `FINISHED/AC`，总耗时 **145 s**（含 Worker 启动/迁移 no-op）。队列等待：avg `109.178 s`、p50 `110.549 s`、p95 `157.156 s`、max `162.793 s`；执行耗时：avg `0.434 s`、p50 `0.456 s`、p95 `0.523 s`、max `0.670 s`。
- 较重程序（20 个 volatile 累加 3e8 的 C++ 提交）：20 × 202，全部 AC；排队 avg `3.140 s` / max `5.998 s`；执行 avg `0.611 s` / p95 `0.649 s` / max `0.664 s`。
- 超载限流：同一账号连续提交，首个 202，其后 9 次 429，`Retry-After: 2`；2.1 s 后恢复 202。

**读取与连接池**（认证混合读取，30 s）：

| 阶段 | 请求数 | 状态 | p50 | p95 | p99 | 吞吐 |
| --- | --- | --- | --- | --- | --- | --- |
| 50 并发（判题空闲） | 5,190 | 全部 200 | 270.5 ms | 540.4 ms | 943.1 ms | 173.0 req/s |
| 100 并发（判题空闲） | 4,991 | 全部 200 | 551.8 ms | 1,443.6 ms | 3,070.1 ms | 166.4 req/s |
| 50 并发（600 条持续判题期间） | 4,777 | 全部 200 | 318.0 ms | **483.8 ms** | 616.6 ms | 159.2 req/s |
| 200 并发过载 10 s | 1,003 | 全部 200 | 1,350.3 ms | 6,468.7 ms | 8,342.2 ms | 100.3 req/s |
| 过载后 50 并发第 1 个 10 s | 1,082 | 全部 200 | 540.8 ms | 675.1 ms | 734.8 ms | 108.2 req/s |
| 过载后 50 并发第 2 个 10 s | 1,038 | 全部 200 | 550.1 ms | 676.1 ms | 721.0 ms | 103.8 req/s |

- 生产实际传入 `DB_POOL_SIZE=10`、`DB_MAX_OVERFLOW=10`、`DB_POOL_TIMEOUT_SECONDS=10`（单 API 进程）；采样 PostgreSQL 总连接峰值 12、Lock 等待 0。
- 100 并发 p95 `1,443.6 ms` 未达 `500 ms` 建议目标；50 并发与持续判题期间 50 并发达标。单 API 进程约 160–173 req/s 封顶，容量限制如实记录。

**缓存与榜单**：

| 操作 | 结果 |
| --- | --- |
| `FLUSHDB` 后练习榜冷读 | 200，20.7 ms |
| 同一榜单热读 | 200，5.2 ms |
| `rebuild-rankings` | 126 entries，1.65 s |
| `rebuild-contest-standings 1` | 1 entry，1.34 s |

**Worker / broker 恢复**：

- 停止 Worker 提交 3 条并清空 broker DB1/DB2；重启 Worker 后 Dispatcher 在 **69 s** 内重投并全部 `FINISHED/AC`（attempt_count=1）。
- Worker 在 Python `sleep(2)` 任务 `RUNNING` 时以 1 s 超时强停；Dispatcher 在租约到期后回队，新 Worker attempt=2，**76 s** 后 `FINISHED/AC`。
- 真实沙箱故障注入、编译/运行边界与跨进程恢复由 `tests/test_judge_real.py` 25 项覆盖并通过。

### 11.8 备份、恢复与历史重判（目标栈）

| 步骤 | 结果 |
| --- | --- |
| 备份 | backend 容器内 `python -m app.backup create --backup-root /data/backups`：0.25 s，`db.dump` 739 KB，`testdata.tar.gz` 840 B，2 测试集 / 3 测试点 / 6 文件校验通过 |
| 恢复 | 新库 `oj_restored` + `/data/restored-testdata`：0.71 s，users=127、problems=1003、submissions=10627、contests=1、suites=2、cases=3、verified_files=6 |
| 榜单重建 | 恢复目标上 `rebuild-rankings` 126 entries、`rebuild-contest-standings 1` 1 entry |
| 历史重判 | 对恢复库提交 #1 创建 generation 3（run 10629，QUEUED，版本一致）；同一恢复库上临时 Dispatcher + Worker 经真实 go-judge 执行，最终 `FINISHED/AC`，attempt=1 |

### 11.9 回归门禁

| 检查 | 结果 |
| --- | --- |
| 真实判题 | `tests/test_judge_real.py` 25 passed；`tests/test_p5_worker.py` 2 passed |
| 新入口回归 | `tests_unit/test_deploy_entrypoints.py` 5 passed |
| 后端全量 | WSL2 Linux venv：`pytest -q tests tests_unit` → **326 passed、51 skipped，81.86 s**；skip 为 27 项真实沙箱（未设 `OJ_REAL_JUDGE`）与 24 项需 PostgreSQL 客户端工具的备份脚本用例（备份/恢复已在目标容器实测） |
| 静态 | `ruff check .` All checks passed；`ruff format --check .` 108 files；`mypy app` 74 source files 通过；`uv lock --check` 通过 |
| 前端 | `pnpm test` 56 passed；`pnpm type-check` 通过；`pnpm build` 通过（Monaco 2.29 MB chunk 告警仍在） |

### 11.10 已知限制与待独立验收

- 目标环境为 WSL2 单机（1.9 GiB 内存），不是独立物理 Linux 机；WSL 服务在压力下偶发 `WSAETIMEDOUT`，已用保活进程维持，但采样/命令仍可能超时。
- 100 并发读取 p95 `1,443.6 ms` 超过 `500 ms` 建议目标；单 API 进程容量约 160–173 req/s。未验证 Linux 多 worker / 更高规格。
- 入口为 HTTP，未实测 HTTPS `Secure` Cookie；外层 TLS 代理链与 `set_real_ip_from` 仅文档化。
- 镜像标识为本地构建 ID（`4e4da4742fa2`、`11aa45b1ca31`、`b74dbb187e25`），不是镜像仓库 digest。
- 压测客户端与数据准备在容器内执行；两个“独立来源”是 Compose 私有网络上的固定地址，不是公网独立客户端。
- 恢复与重判的 one-off Dispatcher/Worker 在 backend 容器内运行，验证后已停止；生产 Compose 的常驻 Worker 仍指向 `oj_prod`。

## 1. 环境与版本

| 项目 | 实测值 | 备注 |
| --- | --- | --- |
| 主机 | Windows 10 IoT Enterprise LTSC 19044，AMD Ryzen 9 7940H（8C/16T），15.2 GiB | 单机开发环境 |
| Python | 3.12.13（`backend/.venv`） | `uv 0.11.19`，`uv lock --check` 通过 |
| Node / pnpm | v22.22.2 / 10.34.7 | `pnpm install --frozen-lockfile` 通过 |
| PostgreSQL | 17.6（本机独立实例，测试端口 15432 / 联调端口 5432） | 非 Docker；WSL2 被安全策略拦截 |
| Redis | 7.4.0（本机独立实例，16379） | Celery broker/result 分别 DB 1/2 |
| FastAPI | 0.162.0 | 锁文件 `backend/uv.lock` |
| SQLAlchemy / Alembic | 2.1.8 / 1.20.1 | 迁移 head `0005_ops` |
| Vue / Vite | 3.5.45 / 8.3.6 | 生产构建 6.0 MiB（Monaco 体积告警仍在） |
| go-judge | v1.14.0（镜像定义） | **未运行**：5050 不可达 |
| 判题工具链 | Ubuntu 24.04 + g++ 13.3.0 + Python 3.12.3（Dockerfile 定义） | 镜像未构建，无 digest |
| Nginx | 1.27（配置与镜像定义） | **未运行**：本机无 Nginx/Docker |

WSL2 / Docker 在本轮被安全策略阻止（`wsl.exe`、`docker` 均不可用），因此未使用 `deploy/compose.dev.yml`、`compose.test.yml` 与 go-judge 容器；数据库、Redis 使用同版本独立实例替代。独立复核记录中 WSL2 Compose 可用，与本轮执行环境不同。

## 2. 数据规模

在空数据库 `oj_p7` 上执行 5 个迁移，导入演示题与管理/普通账号后，压测数据规模：

| 数据 | 数量 |
| --- | --- |
| 用户 | 100（1 管理员 + 3 演示账号 + 96 压测账号） |
| 题目 / 版本 | 1003 / 1003（1000 道压测题 + 演示题 + P7 E2E 题 + 私有题） |
| 提交 / 判题运行 | 10,004 / 10,006 |
| 比赛 | 1（P7 联调赛，1 题） |
| 测试集 / 测试点 | 2 / 4（演示与 E2E 数据包去重后） |
| 数据库备份 | `db.dump` 902,136 B；`testdata.tar.gz` 604 B；总计 906 KB |

1000 道压测题按 3 种难度循环，每道 1 个已发布版本、无测试集；10,000 条提交按 70% AC / 20% WA / 10% TLE 生成，绑定版本与语言环境，用于列表、个人页和榜单查询。

## 3. A8.1 最终闭环

| 验收项 | 结果 | 证据 |
| --- | --- | --- |
| 干净仓库 + 空库启动 | ✅ 本地通过 | 空库 `oj_p7` → `alembic upgrade head`（5 个迁移）→ `seed-demo` → 创建管理员/用户 → `python -m app`；`/health/live` 200、`/health/ready` 200（database/redis true） |
| 本地同源入口 | ✅ 通过（Vite preview） | `pnpm build` 后 `vite preview` :8080，`/api` 代理到 :8000；真实 API 经同源入口完成登录、报名、提交、榜单、管理操作。Nginx 运行未验，见 §8 |
| 数据库升级与应用重启 | ✅ 通过 | 已有数据上 `alembic upgrade head` 为 no-op；API 多次重启后计数/业务行不变；Worker 停止后重启，3 条 QUEUED 全部完成（§5） |
| 后端检查与测试 | ✅ 通过 | `pytest -q tests tests_unit` → **345 passed、27 skipped，596.81 s**；Ruff、格式（107 文件）、mypy（74 源文件）通过；`bash -n` 通过 |
| 前端检查与构建 | ✅ 通过 | `pnpm test` 56 passed；`pnpm type-check` 通过；`pnpm build` 成功（Monaco chunk 告警） |
| 浏览器 E2E | ✅ 通过 | Playwright + 本机 Chrome，经生产构建同源入口完成用户与管理员闭环（§4） |
| 真实沙箱测试与故障注入 | ⚠️ 部分 | 真实沙箱被环境阻断：`OJ_REAL_JUDGE=1` 首个用例 `JudgeUnavailable: All connection attempts failed`；常规运行 27 项真实沙箱用例 skip。Worker 重启、队列积压、缓存清空、备份恢复已实测（§5、§7） |
| 已知限制与阻断项 | ✅ 已记录 | §8 |

### 浏览器 E2E 步骤

用户（alice）：

1. `/login` 输入账号密码，跳转首页，导航显示登录态。
2. `/contests/1` 报名成功（`已报名`），比赛处于进行中。
3. 打开题 A，Monaco 输入 C++17 A+B，点击提交，跳转 `/contests/1/submissions/1`；详情显示 `待评测 / 排队中`，测试点表显示等待结果。
4. `/contests/1/standings` 显示 Alice、待判 1、通过 0，临时榜标记正确。

管理员（admin）：

1. `/admin/ops` 对提交 1 发起批量重判，结果表显示 `accepted`、generation 3；数据库确认新 run 为 QUEUED。
2. `/admin/problems` 新建题目 `P7 管理员建题`（公开），填写题面/输入输出/样例，上传 `.zip` 数据包，保存草稿并发布；公开题库列表可见该题。

截图保存在执行机临时目录（`p7-submission.png`、`p7-standings.png`、`p7-admin-ops.png`、`p7-admin-problem.png`、`p7-problems.png`），未纳入仓库。

## 4. API 与容量实测

### 4.1 读取与提交受理

100 个虚拟会话（真实账号轮换，含管理员/普通用户）混合请求题库列表、题目筛选、`/auth/me`、个人页、比赛榜、提交列表；提交阶段 20 次/秒持续 30 秒。

| 场景 | 请求数 | 状态码 | p50 | p95 | p99 | 吞吐 |
| --- | --- | --- | --- | --- | --- | --- |
| 50 并发读取（修复后） | 5,911 / 30 s | 全部 200 | 177.4 ms | **377.6 ms** | 641.7 ms | 197 req/s |
| 100 并发读取（修复后） | 5,859 / 30 s | 全部 200 | 412.2 ms | **929.6 ms** | 1,322.2 ms | 195 req/s |
| 提交受理（20/s × 30 s） | 600 | 600 × 202，0 × 429/5xx | 18.3 ms | **21.2 ms** | 26.7 ms | 20.0 提交/s |
| 100 并发读取（优化前） | 176 / 30 s | 126 × 200、49 × 超时、1 × 500 | 28,829 ms | 30,251 ms | 30,311 ms | — |

首轮读取失败原因：SQLAlchemy 默认连接池 5 + 10 溢出，100 并发下 30 s 池等待超时并返回 500。修复为可配置 `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` / `DB_POOL_TIMEOUT_SECONDS`，压测使用 40 + 20；随后发现提交列表逐行 N+1（每行 6 次查询），改为批量取用户/题目/语言/有效运行/比赛标号后，单请求 20 行从 ~74 ms 降至 ~29 ms。

**容量结论**：单 Windows 进程 API 约 195 req/s 封顶；50 并发 p95 达标（<500 ms），100 并发 p95 930 ms 未达标。生产建议 Linux 多 worker + 连接池按 `max_connections` 调优；本轮未验证多进程。

### 4.2 判题容量

**未测得**。go-judge 未运行，Worker 调用返回 `JUDGE_UNAVAILABLE`，按 3 次尝试后转 `SE`。无真实队列等待、执行耗时与判题吞吐数据；不以合成 SE 数据代替。

### 4.3 缓存与榜单

| 操作 | 结果 |
| --- | --- |
| 清空 Redis DB0 后首次练习榜 | 38.7 ms（回源数据库并写缓存） |
| 同一榜单缓存命中 | 3.3 ms |
| `rebuild-rankings`（99 条，恢复库） | 1.71 s |
| `rebuild-contest-standings 1` | 1.62 s，1 条 |
| 持续读取压测中访问比赛榜 | 全部 200，无 5xx |

## 5. 故障与恢复

| 场景 | 操作 | 结果 |
| --- | --- | --- |
| Worker 退出后积压 | 停止 Worker，提交 3 条（alice/bob/carol），确认 QUEUED 后重启 Worker | 24.77 s 内 3 条全部 `FINISHED`；每条 3 次尝试后 `SE`（go-judge 不可达），无任务丢失 |
| Redis 消息清空 | 清空 broker DB1/DB2 后重新提交 3 条，确认 QUEUED 再启动 Worker | 3 条全部投递并完成（24.77 s，均为无沙箱 `SE`）；消息长期丢失后的扫描重投沿用 A4/A7 证据 |
| 应用重启 | 多次停止/启动 API | 数据、会话与队列状态保留；`ready` 恢复 200 |
| 缓存清空 | `FLUSHDB` Redis DB0 | 榜单回源重建，冷 38.7 ms / 热 3.3 ms |
| 备份恢复 | 见 §7 | 通过 |

## 6. 权限与边界核对

| 检查 | 结果 |
| --- | --- |
| 私有题目详情（匿名 / 普通用户） | 404；管理员 200 |
| 普通用户访问管理接口 | 404 |
| 他人比赛提交详情/源码（匿名 / bob） | 404；本人 200 |
| 无 CSRF 提交（带合法 Origin） | 403 `CSRF_TOKEN_MISSING` |
| 非法 Origin 提交 | 403 `ORIGIN_NOT_ALLOWED` |
| 会话 Cookie | `HttpOnly; SameSite=lax; Path=/`；开发 `Secure=false`，生产需 HTTPS + `SESSION_COOKIE_SECURE=true` |
| 静态入口探测 `/data/testdata/`、`/testdata/`、`/.oj-restore-attempt`、`/../backend/.env` | Vite preview 返回 SPA `index.html`（200，665 B），无测试数据或秘密泄漏；Nginx 配置对这些路径返回 404，但未运行验证 |

## 7. 备份与恢复

- 备份：`backup.sh` 对 `oj_p7`（100 用户 / 1003 题 / 10,004 提交）在线执行，`storage_write_lock` + 快照，逐测试点校验；耗时 **1.05 s**，产物 906 KB，manifest 计数与数据库一致。
- 恢复：新库 `oj_p7_restored` + 新目录，清单/解包/暂存库核对/单事务恢复/发布/复核全部通过；耗时 **3.16 s**，`users=100 problems=1003 submissions=10004 contests=1 suites=2 cases=4`。
- 恢复后重建：练习榜 99 条（1.71 s）、比赛榜 1 条（1.62 s）；抽查 alice 昵称、`a-plus-b` 状态/可见性、7,000 条有效 AC 均一致。
- 失败重试与 `--force`/身份校验沿用 `tests/test_p6r_backup.py` 25 项回归（全量测试已包含）。

## 8. 待验收项、已知限制与上线阻断

### 阻断上线（需目标 Linux 环境复验）

1. **真实 go-judge 沙箱未运行**：`127.0.0.1:5050` 不可达，`OJ_REAL_JUDGE=1` 在文件列表阶段报 `JudgeUnavailable`；27 项真实沙箱用例 skip。需在具备 privileged/cgroup 的 Linux 上构建 `fastapi-oj-judge:1.14.0`，执行 A3/A4 真实用例与 A8.2 判题吞吐，记录镜像 digest。
2. **Nginx 容器入口未运行**：本机无 Nginx/Docker；E2E 使用 Vite preview 同源入口。需在目标环境执行 `nginx -t` 并用 `deploy/compose.prod.yml` 验证静态回退 404、`/api` 反代、Cookie/CSRF 与上传。
3. **生产镜像未构建**：`deploy/Dockerfile.backend`、`Dockerfile.frontend`、`compose.prod.yml` 仅通过 YAML 解析与静态审阅，未构建，无镜像 digest。

### 容量与性能

4. 100 并发读取 p95 929 ms，未达建议目标 500 ms；50 并发 p95 378 ms 达标。单 Windows 进程约 195 req/s；需 Linux 多 worker 或更高规格复测。
5. 未执行“超载突发 → 429 → 恢复”专项；限流规则由既有 API 回归覆盖（A4/A5/A7R），本轮只验证了 20/s 正常受理与积压恢复。
6. 判题队列等待、执行耗时、判题吞吐、真实 SE 比例均无数据（无沙箱）。

### 其他

7. 前端生产包 6.0 MiB，Monaco chunk 超过 500 kB 告警；功能不受影响，可按需拆包。
8. Vite preview 对未知路径做 SPA 回退（200 index.html），与 Nginx 配置的 404 语义不同；未泄漏测试数据，但生产必须用 Nginx 复核。
9. 备份恢复的 `verify` 阶段需要 `CREATEDB`，恢复角色需要目标库 `public` CREATE（标记表）。
10. 同一目标并发恢复未串行化；覆盖授权依赖 `st_dev`/`st_ino`（详见 `OPERATIONS.md` §7.5）。

## 9. 复现命令

```bash
# 后端测试（测试依赖在 15432/16379；Windows 用短 basetemp 规避 WinError 206）
cd backend
OJ_PG_BIN=/path/to/pg/bin uv run --frozen python -u -m pytest -q tests tests_unit --basetemp=/tmp/ojtest

# 静态
uv run ruff check . && uv run ruff format --check . && uv run mypy app && uv lock --check

# 前端
cd ../frontend && pnpm install --frozen-lockfile && pnpm test && pnpm type-check && pnpm build
pnpm exec vite preview --host 127.0.0.1 --port 8080   # /api -> :8000

# 真实沙箱（需 Linux + go-judge v1.14.0）
cd ../backend && OJ_REAL_JUDGE=1 uv run --frozen pytest -q tests/test_judge_real.py

# 备份 / 恢复
cd ..
DATABASE_URL=postgresql+psycopg://oj:oj@127.0.0.1:5432/oj \
TEST_DATA_DIR=/srv/oj/testdata BACKUP_ROOT=/srv/oj/backups bash deploy/backup/backup.sh
BACKUP_DIR=/srv/oj/backups/<stamp> \
TARGET_DATABASE_URL=postgresql+psycopg://oj:oj@127.0.0.1:5432/oj_restored \
TARGET_TEST_DATA_DIR=/srv/oj-restored/testdata bash deploy/backup/restore.sh
```

## 10. A8 清单对照

| 条目 | 状态 |
| --- | --- |
| 干净仓库/空库启动全部必要服务 | 本地通过（PG/Redis 独立实例；Docker 路径未验） |
| 本地同源账号、刷题、比赛、管理操作 | 通过（Vite preview；Nginx 未验） |
| 数据库升级、应用重启保留数据与任务恢复 | 通过 |
| 后端检查、集成测试、前端类型/构建、浏览器 E2E | 通过 |
| 真实沙箱测试与故障注入报告 | 沙箱阻断；故障注入部分通过 |
| 已知限制、待验收项、阻断项 | 已记录 |
| 1000 题、10000 提交、百名用户 | 通过 |
| 100 虚拟用户混合认证读取 | 通过（100 并发 p95 930 ms） |
| 20 次/秒持续 30 秒受理 | 通过（600/600 202） |
| 真实轻/重题判题吞吐 | 未执行（无沙箱） |
| 持续判题时查询排行榜 | 未执行（无沙箱）；读取压测含比赛榜 |
| 缓存失效后榜单重建 | 通过（冷 38.7 ms / 重建 1.71 s） |
| 超载限流与积压恢复 | 积压恢复通过；超载突发未执行 |

## A8.9 首个发版候选验证（`d398937`，2026-11-23）

在 WSL2 Linux 上用生产 Compose、真实 Nginx HTTPS、真实 go-judge 与独立测试栈完成候选验证。除本文档改动外，候选源码即 `d398937`。结论：**候选范围内未发现上线阻断缺陷**；100 并发读取 p95 1.11 s 未达 500 ms 目标，建议上线前按 API 多进程/多副本扩容，详见 §6。

### 1. 候选、锁文件与环境

| 项 | 实测 |
| --- | --- |
| 候选提交 | `d398937f5468e92fb0f6d282ef4d59c9531abdaa`（工作区仅 A12R 复核文档改动） |
| `backend/uv.lock` SHA256 | `9ee188447d0090f0663567a44c560b95c6629b2f894eda0abe56fb9f669aee3f` |
| `frontend/pnpm-lock.yaml` SHA256 | `a2d4deb1de5b3ac3a6d868d31776c2dc6c0981be07507154a9a8e48d072f4534` |
| 主机 | WSL2 Linux 6.18.58.1-microsoft-standard，16 vCPU，MemTotal 4,009,860 kB |
| Docker / Compose | Docker 29.9.3 / Compose v5.7.0 |
| PostgreSQL / Redis | PostgreSQL 17.11 / Redis 7.4.12 |
| 判题沙箱 | go-judge v1.14.0，`privileged=true`、`cgroupns=host`，`-parallelism=2`；g++ 13.3.0、Python 3.12.3 |
| 编排 | Compose 项目 `oj-rc`，HTTP 18080、HTTPS 18443、judge-proxy 127.0.0.1:15050，库 `oj_rc`，独立 pgdata/redisdata/testdata/backups 卷 |
| 镜像 | backend `fastapi-oj-backend:rc-d398937`（`e9697cad2752`，digest `sha256:e9697cad…872c`）；frontend `fastapi-oj-frontend:rc-d398937`（`eb892d2c8a4e`）；judge `fastapi-oj-judge:1.14.0`（`025435e36cfb`）；postgres:17 `748a18a54d38`；redis:7 `2e3eb11462c4`；nginx:1.27-alpine `65645c7bb6a0` |
| 迁移 | `oj-rc-migrate-1` 退出码 0（2026-11-23T04:10:41Z）；`live`/`ready` 在 HTTP 与 HTTPS 均 200 |
| 独立测试栈 | `fastapi-oj-test`（15432/16379），与 RC 数据隔离 |

构建与启动命令（工作区根目录）：

```bash
docker compose -p oj-rc -f deploy/compose.prod.yml --env-file /mnt/c/Users/mjr/AppData/Local/Temp/oj-rc/oj-rc.env \
  -f /mnt/c/Users/mjr/AppData/Local/Temp/oj-rc/override.yml up -d --build
```

### 2. 回归与静态门禁

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 后端全量 | `pytest -q tests tests_unit` | **344 passed / 56 skipped，117.39 s** |
| 真实判题 | `OJ_REAL_JUDGE=1 JUDGE_URL=http://127.0.0.1:15050 JUDGE_AUTH_TOKEN=… pytest tests/test_judge_real.py tests/test_p5_worker.py` | **28 passed，45.12 s** |
| 备份用例 | 生产镜像内 `UV_PROJECT_ENVIRONMENT=/tmp/venv pytest tests/test_p6r_backup.py` | **25 passed，107.67 s** |
| 后端静态 | `ruff check .`、`ruff format --check .`、`mypy app`、`uv lock --check` | 全部通过 |
| 前端依赖 | `pnpm install --frozen-lockfile` | 通过 |
| 前端测试 | `pnpm test` | **18 files / 101 passed** |
| 前端类型/构建 | `pnpm type-check`、`pnpm build` | 通过（仅既有 Monaco chunk 体积提示） |

跳过项为需显式启用的真实沙箱/Windows 原生/外部依赖用例；真实沙箱与备份用例已在上表单列实跑。Windows 原生开发模式本轮未在 Linux 候选栈重跑，沿用 A8R 的 `tests/test_judge_windows.py` **3 passed** 证据，MLE/RE 仍为待验证项。

### 3. HTTPS、Cookie、CSRF 与限流

入口链：浏览器 → `tls`（nginx 1.27-alpine，18443，自签证书）→ `nginx`（80）→ `backend`（8000）。实际传入 `SESSION_COOKIE_SECURE=true`，`ALLOWED_ORIGINS=https://127.0.0.1:18443,https://localhost:18443`。

| 项 | 实测 |
| --- | --- |
| 会话 Cookie | `Set-Cookie: oj_session=…; HttpOnly; SameSite=lax; Secure` |
| 无 CSRF 的写请求 | 403 `CSRF_TOKEN_MISSING` |
| 错误 CSRF | 403 `CSRF_TOKEN_INVALID` |
| 登录限流 | 同 IP 连续失败 8 次后 429，`Retry-After: 42`；伪造 `X-Forwarded-For` 仍被 429（只信任 Nginx 地址） |
| 健康检查 | HTTP 18080 / HTTPS 18443 的 `live`、`ready` 均 200 |

### 4. 浏览器闭环（真实 Nginx HTTPS）

Playwright + 本机 Chrome，`ignoreHTTPSErrors`，截图见 [rc-evidence](rc-evidence/)。

| 路径 | 断言 | 证据 |
| --- | --- | --- |
| 管理员编辑比赛 | 加公开题为第二题、上下移动恢复原序、保存成功 | [01](rc-evidence/01-admin-reordered.png) |
| 重开详情 | 顺序与绑定保持 `A=私有题 v1(id 2/2)`、`B=公开题 v1(id 1/1)` | [02](rc-evidence/02-admin-bindings-reopen.png)、[03](rc-evidence/03-admin-published.png) |
| 发布 | 状态 `published`，phase `upcoming`，绑定版本不变 | 同上 |
| 普通用户练习 | 注册→搜索→提交 C++→终态 AC | [04](rc-evidence/04-user-practice-ac.png) |
| 练习状态与榜单 | 题库行显示“已通过”；练习榜出现 rcuser（solved=1） | [05](rc-evidence/05-user-practice-status.png)、[06](rc-evidence/06-user-practice-ranking.png) |
| 比赛 | 报名→到点开赛→打开私有题 A→提交→AC | [09](rc-evidence/09-user-contest-ac.png) |
| 比赛榜 | rcuser 排名 1、通过 1、非临时结果 | [10](rc-evidence/10-user-contest-standings.png) |
| 管理员批量重判 | 提批成功；`/contests/1/submissions/11002` 回读 generation 2、verdict/effective 均 AC、绑定 `problem_version.id=2/v1`、attempts=1 | [12](rc-evidence/12-admin-batch-rejudge.png)、[21](rc-evidence/21-standings-after-rejudge.png) |
| 开赛后锁定 | 页面提示“比赛已开始，配置只读”；PATCH 返回 409 `CONTEST_STARTED`；绑定仍 v1 | [13](rc-evidence/13-admin-contest-locked.png) |
| 账号禁用/启用 | 禁用后登录被拒“账号已被禁用，请联系管理员”；启用成功 | [14](rc-evidence/14-admin-user-disabled.png)、[15](rc-evidence/15-disabled-login-rejected.png) |
| 一次性密码恢复 | 管理端发放凭据→`/reset-password` 设置新密码→新密码登录；旧密码报“用户名或密码错误” | [17](rc-evidence/17-new-password-login.png)、[20](rc-evidence/20-old-password-rejected.png)（凭据截图未入库） |
| 权限边界 | 匿名访问私有题 404；匿名/他人访问练习提交源码均 404；他人访问私有题 404 | [18](rc-evidence/18-anon-private-404.png)、[19](rc-evidence/19-other-user-permissions.png) |

说明：练习提交详情接口对 `context=contest` 的提交按契约返回 404，比赛提交通过 `/api/v1/contests/{id}/submissions/{sid}` 读取；重判证据以该接口与数据库回读为准。

### 5. 容量实测

数据准备：SQL 种子 1,000 道公开已发布题、10,000 条已终态提交（8,000 AC / 2,000 WA）、100 个普通账号；预置 60 个受控会话绕过登录 IP 限流。RC 数据在种子前为 2 题、1 提交，压测后总量约 10,485 提交。

读取（30 s 混合：匿名/登录题库 55%、个人页 25%、练习榜 15%、比赛榜 5%，HTTPS）：

| 并发 | 请求数 | RPS | 错误率 | p50 | p95 | p99 | 备注 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 50 | 5,518 | 182.9 | 0 | 256.6 ms | **448.4 ms** | 517.3 ms | 达到 500 ms 目标 |
| 100（2×50 客户端进程） | 4,807 | 约 157.6 | 0 | 608.3 ms | **1,112.9 ms** | 1,468.9 ms | 未达目标 |

资源采样：backend CPU 89.8–96.8%（单 uvicorn 进程接近单核饱和），PostgreSQL 42.9–60.0%，Redis <4%，Nginx <9%，负载均值 ≤1.45；DB 连接池 20+20。单客户端进程跑 100 并发时 p95 2,096 ms，确认客户端 TLS/解析也会成为瓶颈，故 100 并发采用双客户端合并统计。**结论：当前单 API 进程形态在 50 并发混合读取下达标（约 183 rps），100 并发需扩容 API 进程/副本。**

提交与积压（20 次/秒 × 30 秒，60 账号轮转，Python 3，真实测试集）：

| 指标 | 实测 |
| --- | --- |
| 受理 | 600 次尝试，**480 受理（202）**，120 次 429 `RATE_LIMITED`（`retry_after=2`，账号间隔限流），无 5xx |
| 判题结果 | 480/480 **AC**，0 SE；全部 generation=1、attempts=1；无同提交多 run |
| 队列等待 | p50 22.95 s，p95 40.98 s；提交窗口结束后约 30 s 排空 |
| 执行耗时 | p50 0.27 s，p95 0.29 s |
| outbox | 481 条事件、无重复 dispatch_seq（多出 1 条为被清理的失败预跑事件，非重复投递） |
| 持续判题时榜单 | 20 次采样全部 200，6.3–18.6 ms |

第一次提交压测误用了无测试集的容量种子题，产生 556 条 SE；该批数据已删除并在真实测试集上重跑，上表为有效重跑结果，不计为产品缺陷。

### 6. 故障恢复（仅候选隔离栈）

| 场景 | 操作与结果 |
| --- | --- |
| 判题中强杀 Worker | 提交 12039 在 COMPILING 时 `docker kill` Worker（04:41:47），租约 04:42:47；75 s 后回到 QUEUED（attempt 1）；04:43:00 启动 Worker，04:43:04 终态 **TLE、attempts=2**，单一 run，无重复结果 |
| Redis broker 丢失 | 停 Worker 后提交 12040（run 12041），Dispatcher 已发布后 `FLUSHDB 1`；run 保持 QUEUED；04:43:18 启动 Worker，Dispatcher 于约 60 s 后追加 seq=2 重投，04:44:19 **AC、attempts=1**，单 run、2 条 outbox |
| go-judge 重启 | 04:44:27 重启 judge，04:44:30 提交，04:44:31 **AC、attempts=1** |

### 7. 备份与切换

| 阶段 | 实测 |
| --- | --- |
| 备份 | `deploy/backup/backup.sh`（生产镜像 + 仓库挂载）0.26 s；`db.dump` 791,039 B、SHA256 `7c985acd…b8df99`；`testdata.tar.gz` 579 B、SHA256 `5fda16f5…c2d74`；清单 v2 记录 users 103 / problems 1002 / versions 1003 / submissions 10485 / contests 1 / suites 3 / cases 6，12 个测试数据文件引用逐一校验 |
| 恢复 | `deploy/backup/restore.sh` 0.76 s 恢复到**空库 `oj_rc_restored` + 卷内 `/data/testdata/restored`**；状态文件 `stage=complete`；`oj_restore_marker` 存在；计数与清单一致，001/002 输入输出 SHA256 与清单一致 |
| 重建榜单 | 恢复目标 `rankings/practice/rebuild` 返回 102 条；`contests/1/standings/rebuild` 返回 1 条；读取榜单正常 |
| 重建容器与历史重判 | 以恢复库/目录启动独立 API、Dispatcher、Worker（独立 Redis DB 3/4/5，复用 RC judge），`ready=200`；对历史比赛提交 11002 提批重判，生成 generation 3（run 12043）**AC、attempts=1**，`problem_version_id=2`（私有题 v1），恢复库 gen1–gen3 均为 ver=2 |

回退路径：候选镜像按 `rc-d398937` 标签保留；回退部署即恢复上一镜像标签（工作区已有 `p7r` 镜像）。数据回退使用上述备份清单与 `restore.sh --force` 回到独立库/目录，再切回原 `oj_rc`；本次未删除原库与原测试数据卷。

### 8. 已知限制与结论

1. 100 并发读取 p95 1,113 ms，超过 500 ms 目标；瓶颈为单 API 进程（CPU 约 95%）与连接池，建议 `--workers`/多副本 + 连接池调优后复测。50 并发 p95 448 ms 达标。
2. 20 次/秒提交在现有账号间隔限流下实际受理约 16/s（480/600），120 次 429 属预期限流；判题队列 p95 等待 41 s，执行 p95 0.29 s。
3. Windows 原生判题本轮未重跑，MLE/RE 仍为待验证；容量数据为 SQL 种子，非 UI 创建。
4. 外层 TLS 仅验证候选自带的 `tls` nginx 终止；若上线改为外层代理，需按实际代理链复核受信地址与 Cookie 域。
5. 前端 Monaco chunk 体积提示仍在，不影响功能。

**上线决策建议**：功能与安全路径通过，可作为首个发版候选；容量按 50 并发混合读取或先扩容 API 后上线。回退见上节。

> 补充（2026-11-23）：随后完成的 A8.9 容量复测（下一节）以 120 账号、6 秒账号间隔重跑提交受理，得到 **600/600 受理**；并以 1/2 API 进程对照读取容量，2 API 在 50 并发下 p95 360–441 ms、100 并发 p95 1,108 ms，100 并发仍未达 500 ms。容量结论以复测节为准。

## A8.9 容量复测（120 账号受理与 1/2 API 进程，2026-11-23）

候选源码仍为 `d398937`，本轮只新增容量实验记录。使用同一 RC 镜像、HTTPS 入口、真实题 `rc-plus` 与真实测试集；未放宽任何限流。

### 1. 20 次/秒提交受理（120 账号，单 API 原配置）

- 120 个测试账号各发 5 次，20 次/秒 × 30 秒；账号间隔约 6 秒；起始待判数 0；每次独立 `Idempotency-Key`。本轮提交 ID 为 12042–12641。
- **600/600 受理（202）**，无 429、无 4xx 业务错误、无 5xx；受理 p50 24.5 ms / p95 32.3 ms / p99 40.9 ms / max 94.8 ms；发送跨度 29.95 s，首末受理跨度 29.91 s，实际 **20.06 次/秒**。
- 终态 **600/600 AC、0 SE**；全部 generation=1、attempts=1、单提交单 run；outbox 600 条、无重复 seq；等待 p50 29.39 s / p95 55.18 s，执行 p50 0.27 s / p95 0.29 s；窗口内比赛榜采样 7–39 ms。
- 与上一轮 480/600 的差异：上一轮 60 账号每 3 秒一次，触发账号间隔限流（120×429）；本轮按方案改为 120 账号每 6 秒一次，未放宽限额即全部受理。上一轮容量数字不再作为受理结论。

命令（工作区外临时脚本，仅用于压测）：

```bash
uv run --with httpx --python 3.12 python submission_load_120.py
```

### 2. 1 个与 2 个 API 进程对照

实验 override 位于临时目录：`override-2api.yml` 增加 `backend2`（同镜像）并把 `nginx` 的 `default.conf` 换成含 `upstream api_pool` 的 `oj-lb.conf`；保留原 `X-Forwarded-For $remote_addr` 清洗、健康检查和唯一 `migrate`。连接预算：单 API 20+20，双 API 各 10+10，API 合计均为 40；`max_connections=100`，另有 worker/dispatcher 各 20+20。客户端固定为 2 个进程（50 并发 = 25+25，100 并发 = 50+50），同一 TLS 入口。

| 配置 | 并发 | 请求数 | RPS | p50 | p95 | p99 | 错误率 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 API | 50 | 4,266 | 141.3 | 316.6 ms | 674.1 ms | 953.0 ms | 0 |
| 1 API（第 2 次） | 50 | 4,467 | 147.9 | 321.7 ms | 548.9 ms | 613.8 ms | 0 |
| 1 API | 100 | 4,406 | 144.0 | 634.4 ms | 1,313.7 ms | 1,792.3 ms | 0 |
| 2 API（第 1 次） | 50 | 8,371 | 277.2 | 166.7 ms | **360.0 ms** | 470.9 ms | 0 |
| 2 API（第 2 次） | 50 | 7,137 | 235.5 | 197.5 ms | **441.1 ms** | 610.9 ms | 0 |
| 2 API | 100 | 7,148 | 233.6 | 360.6 ms | 1,108.4 ms | 1,754.5 ms | 0 |

各路由 p95（ms；1 API 50 与 2 API 50 均取第 1 次样本，混合列为 50 读 + 20/s 写）：

| 路由 | 1 API 50 | 1 API 100 | 2 API 50 | 2 API 100 | 2 API 混合 |
| --- | --- | --- | --- | --- | --- |
| 匿名题库 | 626.9 | 1,361.3 | 333.1 | 1,313.2 | 551.0 |
| 登录题库 | 900.4 | 1,428.8 | 431.9 | 1,387.7 | 656.6 |
| 个人页 | 509.0 | 1,155.0 | 296.1 | 1,186.2 | 557.2 |
| 已通过列表 | 496.3 | 1,301.8 | 295.3 | 954.1 | 523.5 |
| 练习榜 | 309.0 | 290.4 | 97.1 | 132.7 | 361.1 |
| 比赛榜 | 601.3 | 1,362.5 | 316.6 | 1,111.3 | 555.9 |
| 整体 | 674.1 | 1,313.7 | 360.0 | 1,108.4 | 574.8 |

练习榜命中 Redis 短缓存，p95 始终最低；数据库查询路由是 100 并发与混合窗口的主要尾部来源。

客户端确认：2 API 下 50 并发若只用 1 个客户端进程，p95 为 914.6 ms；固定 2 个客户端后为 360.0/441.1 ms，说明单客户端曾是瓶颈，上表统一用 2 个客户端。

资源采样（5 秒间隔）：

| 场景 | API CPU / RSS | PostgreSQL CPU | PG 连接 | 客户端 CPU |
| --- | --- | --- | --- | --- |
| 1 API · 100 并发 | 93.9–98.8% / 109–111 MiB | 46–63% | 47 | 33–39% |
| 2 API · 50 并发 | 各 94.8–95.3% / 105–107 MiB | 98–106% | 39–47 | 60–64% |
| 2 API · 100 并发 | 各 94.4–98.2% / 109–118 MiB | 89–99% | 47 | 约 62% |
| 2 API · 50 读 + 20/s 写 | 各 94–99% | **127–150%** | 49 | 48–53% |

应用未暴露连接池等待指标；采样期间无 `QueuePool`/pool timeout 日志，PG `real_wait` 恒为 5（非 Client 的后台等待），未出现连接耗尽。RSS 约 100–118 MiB/进程。

结论：单 API 实测读取上限约 145 rps；双 API 约 235–277 rps，50 并发 p95 360–441 ms 达标，100 并发 p95 1,108 ms 未达标。双 API 下 API 进程和 PostgreSQL 均接近 CPU 饱和，增加第 3 个 API 前应先验证 DB 余量或查询优化。

### 3. 持续判题中的混合窗口

2 API 配置、50 并发读取（2×25 客户端）+ 20 次/秒提交同时持续 30 秒：

| 指标 | 空闲 50 并发 | 混合窗口 |
| --- | --- | --- |
| 读取请求 / RPS | 7,137–8,371 / 235–277 | 6,202 / 205.0 |
| 读取 p50 / p95 / p99 | 166.7–197.5 / 360–441 / 471–611 ms | 225.7 / **574.8** / 851.1 ms |
| 读取错误率 | 0 | 0 |
| 提交受理 | — | 600/600（202），19.87 次/秒，受理 p95 711.7 ms |
| 判题 | — | 600/600 AC、0 SE；等待 p95 65.18 s，执行 p95 0.37 s |

混合窗口读 p95 比空闲高约 130–215 ms，且 PostgreSQL CPU 达 127–150%；50 并发读取在 20 次/秒持续判题下达不到 500 ms。若上线要求严格 500 ms，应降低峰值提交速率、增加 DB 资源或继续扩容并复测；100 并发在混合负载下未做达标声明。

### 4. 建议配置与回退

- 读取容量按 **2 API（每进程 10+10 连接）+ 50 并发**先行，实测空闲 p95 360–441 ms；100 并发需继续扩容（API 与 PostgreSQL）后复测。
- 受理容量按 **120 账号、6 秒间隔、20 次/秒**验证为 600/600；不要用短间隔多请求制造 429 作为容量结论。
- 2 API 实验只存在于临时 Compose override，未进入候选源码；回退为原单 API `override.yml`。候选仍为 `d398937`，恢复与功能证据沿用 `bbd96a4`。

**证据复核补记**。复测结果已入库，最新证据提交为 `4b28c61`，候选源码与部署默认配置仍为 `d398937`。已核对本机临时目录的单/双 API 读取和混合窗口汇总；`submission-120.json` 对应最后一次混合窗口。单独受理窗口的 20.06 次/秒与 p95 32.3 ms 见本节 §1。双 API 的实验文件保存在 `docs/rc-evidence/`。HTTPS 证据覆盖候选同源链路与应用 Cookie/CSRF 行为，目标证书信任使用实际入口验证。

## 本机试用第一轮修订（2026-11-23）

代码基线 `d398937`，工作树含 `4b28c61` 的容量文档。方案见 [LOCAL_TRIAL_REMEDIATION_PLAN.md](LOCAL_TRIAL_REMEDIATION_PLAN.md)，验收见 A13。

| 项 | 结果 |
| --- | --- |
| 注册/登录/设置防重入 | 表单单入口 + 在途占用；Vitest 4 项（慢注册/慢登录/失败重试/设置双表单） |
| 页内评测结果 | 练习与比赛共用 `InlineSubmissionResult`；202 后 URL 不变，显示状态、资源、通过点数、上次有效结果与详情链接 |
| 幂等与归属 | 202 后新键；网络重试/CSRF 刷新复用原键；发送前复核账号/题目/比赛/语言/源码；浏览器同内容二次提交 #4/#5 |
| 演示题与首页 | 移除占位图与重复标题；隔离空库 seed 干净题面，重复执行不增版本；首页旧阶段文案移除 |
| 顶栏/个人中心 | 主导航四项、账号菜单三项、管理员分组、个人中心设置入口；390px 无横向溢出 |
| 管理写操作 | 题目保存/发布/上传/归档、比赛发布、取消报名、重判与榜单重建补齐在途守卫/目标复核 |
| 验证 | 前端 **118 passed**、type-check/build 通过；后端 `tests_unit` **51 passed**、Ruff 114 文件、mypy 75 文件通过 |
| 真实评测 | Windows go-judge v1.14.0：练习 C++ AC（`通过 2/2`）与比赛题 AC，均在题目页内显示且 URL 不变；详情页 AC 可读 |

未跑：完整后端全量、Linux E2E、发版压测与故障演练，按下一发版候选集中执行。

## A13R A13 独立复核补修（2026-11-23）

基线 `0e217f3`，父提交 `4b28c61`。方案见 [LOCAL_TRIAL_REMEDIATION_PLAN.md §7](LOCAL_TRIAL_REMEDIATION_PLAN.md#7-a13r-独立复核补修)。

| 项 | 修复与证据 |
| --- | --- |
| 会话串号 | 昵称、改密、退出绑定会话版本与用户 ID；首次 CSRF、刷新前、写 store 前复核。旧昵称 200/401、同号重登、旧 403 不重发、旧退出/改密 200/401 均不改新账号；当前保存/401/CSRF 刷新正向通过。`authSession.spec.ts` 13 passed |
| 后台离页归档 | 页面 lifecycle + 会话代次 + 管理员 + 题目/版本 ID 作用域；归档确认后、CSRF 后、发送前复核；切题清空并重载。离页确认、CSRF 挂起切题、保存挂起切题、上传切版本不绑定均 0 写入；有效归档一次、取消可重试。`AdminProblemDetailView.spec.ts` 6 passed |
| 页内 403/404 | 当前请求 403/404 显示错误并停止；6 秒与隐藏/可见不再请求；手动重试只 GET 且单在途；网络故障可恢复终态；旧 401 不注销新账号。`InlineSubmissionResult.spec.ts` 10 passed |

门禁：`pnpm test` **23 files / 142 passed**；`pnpm type-check`、`pnpm build` 通过。后端本轮无改动，沿用 A13 `tests_unit` 51 passed、Ruff 114 文件、mypy 75 文件记录。浏览器故障注入未重启隔离栈，列为待跑；A13 真实 Windows go-judge 证据保留。
