# FastAPI OJ 接口契约（API Contract）

文档日期 2026-11-06。本文是 P0 定稿产物，配套基线文档为 `IMPLEMENTATION_PLAN.md`、`AI_EXECUTION_PROMPTS.md`、`ACCEPTANCE_CHECKLIST.md`。验收依据为 A0。

状态标注约定：

- **[定稿]**：P0 固定，后续阶段按此实现并加测试。
- **[可逆]**：执行者做出的细节选择，不改变产品规则，可低成本调整。
- **[已确认]**：2026-11-06 项目所有者确认采用的默认规则（原第 15.3 节五项，见 §15.3），不再是待确认项。

本文覆盖：通用约定、枚举、最小接口契约（登录 / CSRF / 公开题目 / 比赛题面 / 提交 / 评测 / 排行榜 / 管理版本与数据包）、核心对象关系与状态机、manifest format_version=1 规范、练习榜与比赛榜计算样例。

---

## 1. 通用约定

### 1.1 部署与前缀

- 统一 API 前缀 `/api/v1`，同源部署，Nginx 为唯一入口。
- 开发环境 Vite dev server 代理 `/api` 到 FastAPI，Cookie 与 CSRF 按同源语义处理。
- 文中路由若以 `/` 开头均隐含 `/api/v1` 前缀（`/health/*` 同样挂载在 `/api/v1` 下，同时在根路径暴露别名以便探活，属 [可逆]）。

### 1.2 认证与 CSRF

- Cookie 名 `oj_session`，属性：`HttpOnly`、`SameSite=Lax`、`Path=/`、生产环境 `Secure`（由 `SESSION_COOKIE_SECURE` 配置）。
- 会话令牌：256 bit 随机值，Cookie 保存原令牌，数据库仅保存 SHA-256 摘要。正式会话默认 7 天；匿名预会话默认 24 小时，用于登录/注册前的 CSRF 流程 [可逆]。
- **CSRF 流程 [定稿]**：
  1. 任意客户端先 `GET /auth/csrf`，服务端创建或复用会话，返回 `{"csrf_token": "..."}`；同一会话内该值稳定（多标签页共享）。
  2. 所有非 `GET/HEAD/OPTIONS` 请求必须携带 `X-CSRF-Token` 头，且与服务端会话中的 `csrf_token` 匹配。
  3. 写请求同时校验 `Origin`（缺失时回退 `Referer`），必须属于配置的站点地址集合。
  4. 登录、注册成功后会话轮换（新 Cookie、新 csrf_token），客户端须重新 `GET /auth/csrf`。
  5. CSRF 校验覆盖：注册、登录、退出、改密码、资料编辑、提交、比赛报名/取消、比赛提交、全部管理写操作、multipart 数据包上传。
- 会话撤销：退出删除当前会话；改密码、管理员禁用账号、管理员重置密码均撤销该用户全部会话。

### 1.3 时间格式

- 所有时间字段为 RFC 3339 UTC 字符串，**小数部分固定 3 位毫秒**，以 `Z` 结尾，例如 `"2026-11-06T08:00:00.000Z"`、`"2026-11-06T08:00:00.123Z"` [定稿]。
- 服务端写入与比较使用数据库时间戳的微秒精度；序列化到 API 时四舍五入到毫秒；**任何窗口判定（含比赛 `start <= t < end`）都在服务端用数据库时间以微秒精度完成**，毫秒序列化只影响展示，不影响判定。
- 边界用例以毫秒构造：`start_at` 与 `end_at` 本身含毫秒位（如 `14:00:00.000Z`、`17:00:00.000Z`），等于 `end_at` 的受理一律拒绝。
- 服务器时间以响应中的 `server_time` 字段为基准；前端展示按 Asia/Shanghai 转换，倒计时只用 `server_time` 校准。

### 1.4 编号格式

- 所有数据库 bigint 主键在 JSON 中序列化为**字符串**：`"12"`、`"10001"` [定稿]。适用于 `user_id`、`problem_id`、`problem_version_id`、`submission_id`、`run_id`、`contest_id`、`test_suite_id`（不透明 id）、`tag_id` 等。
- `page`、`page_size`、`total`、`rank`、计数、限制、耗时、内存等**统计与分页数值为 JSON 整数**，不字符串化 [定稿]。
- slug、username、label（如 `"A"`）、case id（如 `"001"`）为普通字符串。

### 1.5 分页

- 查询参数：`page`（默认 1，最小 1）、`page_size`（默认 20，最小 1，最大 100）。超限返回 422 `VALIDATION_ERROR`。
- 响应信封：`{"items": [...], "page": 1, "page_size": 20, "total": 137}`。`total` 为 JSON 整数。
- 排行榜响应在此基础上附加 `generated_at`、`rule_version`（见第 8、9 节）。

### 1.6 错误对象与状态码 [定稿]

所有非 2xx 响应体：

```json
{
  "code": "RATE_LIMITED",
  "message": "提交过于频繁，请稍后再试",
  "details": null,
  "request_id": "01J..."
}
```

- `code`：大写蛇式错误码，必有，程序判断依据。
- `message`：可直接展示的中文说明。
- `details`：`object | null`，仅承载可公开结构化信息（如字段错误列表、验证报告错误）。
- `request_id`：与结构化日志关联。

| 状态码 | 使用场景 |
| --- | --- |
| 200 | 读取、幂等写操作成功 |
| 201 | 创建资源成功 |
| 202 | 提交受理、重判受理（含幂等重放，见 1.7；数据包上传为同步校验，成功用 201，见 §10.2） |
| 204 | 无响应体的删除/退出 |
| 401 | 未登录、会话失效，或凭据错误（`AUTH_REQUIRED`、`SESSION_EXPIRED`、`INVALID_CREDENTIALS`） |
| 403 | 已知公开资源的操作/读取权限不足，或账号状态不足（CSRF、Origin、`ACCOUNT_DISABLED`）；管理路由对非管理员不用 403（见 §1.8） |
| 404 | 资源不存在，或私有资源对当前身份表现为不存在 |
| 409 | 状态冲突（幂等冲突、窗口冲突、重复操作） |
| 413 | 请求体/源码/数据包体积超限（对方案 §11 状态码表的最小扩展，[可逆]） |
| 422 | 结构或业务校验失败 |
| 429 | 限流或配额超限，带 `Retry-After` 头 |
| 500 | 未预期服务端错误，`code=INTERNAL_ERROR`，仅回 `request_id` |
| 503 | 依赖未就绪，`code=SERVICE_UNAVAILABLE` |

错误码表（`code` → 状态码）：

| code | 状态 | 说明 |
| --- | --- | --- |
| `VALIDATION_ERROR` | 422 | 字段校验失败，`details.fields` 列出字段与原因 |
| `BUDGET_EXCEEDED` | 422 | 发布前最坏运行预算超限，`details` 含 `worst_case_seconds`、`budget_seconds`、`case_count`、`language_key`、`wall_ms`；P3-R 追加 |
| `AUTH_REQUIRED` | 401 | 匿名访问需要登录的资源 |
| `SESSION_EXPIRED` | 401 | 会话过期或已撤销 |
| `INVALID_CREDENTIALS` | 401 | 用户名或密码错误（不区分用户是否存在；**先校验密码，只有密码正确且账号禁用才返回 `ACCOUNT_DISABLED`**，避免用户枚举） |
| `ACCOUNT_DISABLED` | 403 | 密码正确但账号已禁用时的登录尝试，或禁用账号的其他操作 |
| `CSRF_TOKEN_MISSING` | 403 | 缺少 `X-CSRF-Token` |
| `CSRF_TOKEN_INVALID` | 403 | 令牌不匹配（含登录后未重新获取） |
| `ORIGIN_NOT_ALLOWED` | 403 | Origin/Referer 校验失败 |
| `FORBIDDEN` | 403 | 已知公开资源上的角色/状态权限不足；**保留码**——管理路由 `/admin/*` 对非管理员一律 404（§1.8），V1 无其他使用点 |
| `NOT_FOUND` | 404 | 不存在或无权访问（私有资源统一 404） |
| `USERNAME_TAKEN` | 409 | 用户名已存在（按小写规范化判重） |
| `IDEMPOTENCY_KEY_REQUIRED` | 422 | 提交/重判缺少 `Idempotency-Key` |
| `IDEMPOTENCY_KEY_CONFLICT` | 409 | 同键不同内容 |
| `CONTEST_NOT_FOUND` | 404 | 比赛不存在或未发布 |
| `CONTEST_NOT_STARTED` | 403 | 比赛开始前读取题面/提交 |
| `CONTEST_NOT_REGISTERED` | 403 | 未报名读取赛中题面或提交 |
| `CONTEST_ENDED` | 409 | `submitted_at >= end_at` 或已取消 |
| `REGISTRATION_CLOSED` | 409 | 报名窗口外 |
| `REGISTRATION_ALREADY_EXISTS` | 409 | 重复报名 |
| `CONTEST_CANCELLED` | 409 | 已取消比赛的写操作 |
| `CONTEST_ALREADY_STARTED` | 409 | 开始后修改锁定的规则、时间或题目版本 |
| `LANGUAGE_NOT_ALLOWED` | 422 | 站点当前未启用该评测语言或当前平台不支持 |
| `SOURCE_TOO_LARGE` | 413 | 源码超 64 KiB |
| `PENDING_LIMIT_REACHED` | 429 | 本人待判提交超配额（默认 5） |
| `PROBLEM_NOT_PUBLISHED` | 404 | 草稿/私有题目对当前身份不可见 |
| `PROBLEM_VERSION_CHANGED` | 409 | 请求中的题面版本与当前公开发布版本不同，刷新题面后可重新操作 |
| `VERSION_NOT_DRAFT` | 409 | 对已发布版本执行编辑 |
| `NO_DRAFT_VERSION` | 409 | 需要草稿版本但不存在 |
| `TEST_SUITE_INVALID` | 422 | manifest/文件校验失败，`details.errors` 定位 |
| `UPLOAD_TOO_LARGE` | 413 | ZIP 超 100 MiB 或单文件/解压总量超限 |
| `REJUDGE_IN_PROGRESS` | 409 | 当前目标评测尚未到终态时再次重判 |
| `RATE_LIMITED` | 429 | 触发频率限制 |
| `QUEUE_UNAVAILABLE` | 503 | 队列依赖暂不可用 |
| `SERVICE_UNAVAILABLE` | 503 | 就绪检查失败 |
| `INTERNAL_ERROR` | 500 | 未预期错误 |

### 1.7 幂等 [定稿]

- `POST /submissions`、`POST /contests/{id}/submissions`、`POST /admin/submissions/{id}/rejudge` 必须携带 `Idempotency-Key` 头：8–128 字符，可打印 ASCII（推荐 UUID v4）。
- **作用域与哈希 [定稿]**：唯一键为 `(user_id, scope, idempotency_key)`，其中 `scope ∈ {submit.practice, submit.contest, rejudge, rejudge.batch}`（`rejudge.batch` 为 P6 追加），同一用户在不同 scope 下可复用相同键而互不冲突。
  - `request_hash = SHA-256(canonical_request)`；`canonical_request` 为按固定字段顺序拼接的规范序列：`scope`、路由模板标识（比赛提交含 `contest_id`，重判含 `submission_id`）、请求体全部字段（字符串值按原字节，源码先单独取 `SHA-256(source_code 原始 UTF-8 字节)` 再参与拼接），字段缺失记为空串。`reason` 等请求体字段全部参与哈希，任何内容差异都视为不同请求。
  - 练习与比赛提交即使源码相同，也因 `scope` 不同而互不冲突；重判哈希由 `submission_id` 与 `reason` 决定。
- 相同 `scope` 下相同键 + 相同 `request_hash`：返回**原受理结果**，状态码同为 202，响应体与首次一致（同一 `submission_id`、原 `submitted_at`）。幂等重放**不重新校验比赛窗口、配额或语言当前状态**，但重新执行身份、会话、CSRF 与当前访问权限检查 [定稿，回应方案 §7.1 的 202/200 二选一]。初查、取得并发保护后的复查与写入冲突回滚后的处理共用同一授权判定；比赛取消时重放返回 409 `CONTEST_CANCELLED`，权限不足时不泄露原受理信息。
- 相同 `scope` 下相同键 + 不同内容：409 `IDEMPOTENCY_KEY_CONFLICT`。
- **管理端批量重判的判定顺序 [P6-R]**：`scope=rejudge.batch` 的幂等查询先于运行时批量上限与分钟限流；重放不消耗限流计数，配额用尽时仍返回原 200（§10.6）。
- 缺少键：422 `IDEMPOTENCY_KEY_REQUIRED`。
- 提交按钮网络重试必须复用同一键（前端约定，A5 验收）。

### 1.8 权限总则

- 无权访问的私有资源（私有/草稿题面、他人源码与编译日志、隐藏测试数据、未发布比赛）一律返回 404 `NOT_FOUND`，不泄露存在性；已知公开资源因状态不可用返回 403/409。
- **管理路由 `/admin/*` 对非管理员（含匿名）统一 404 `NOT_FOUND`**，不暴露管理接口的存在性；`FORBIDDEN` 403 不用于管理入口（权限状态码冲突已按此收敛，[已确认] 口径见方案 §11：403 仅表示已知公开资源操作权限不足）。
- 隐藏测试输入、标准答案、沙箱内用户输出、存储路径、内部错误诊断，不出现在任何面向普通用户的响应模型中。
- 通用提交详情 `GET /submissions/{id}` 按提交上下文（practice/contest）重新授权；比赛提交的列表只在比赛路由内提供。

---

编号型路径和筛选参数按正十进制 bigint 校验（范围 1..9223372036854775807）。无效路径编号沿用资源不存在的 404，错误筛选返回 422。练习提交的详情、源码和评测历史仅接受练习提交编号。

## 2. 枚举与状态 [定稿]

| 枚举 | 取值 |
| --- | --- |
| `role` | `user`, `admin` |
| `account_status` | `active`, `disabled` |
| `problem_visibility` | `private`, `public` |
| `problem_status` | `draft`, `published`, `archived` |
| `difficulty` | `easy`, `medium`, `hard` |
| `checker` | `tokens`（默认）, `exact` |
| `submission_context` | `practice`, `contest` |
| `run_state` | `QUEUED`, `COMPILING`, `RUNNING`, `FINISHED` |
| `verdict` | `AC`, `WA`, `CE`, `TLE`, `MLE`, `OLE`, `RE`, `SE`, `SKIPPED` |
| `contest_status`（管理状态） | `draft`, `published`, `cancelled` |
| `contest_phase`（按数据库时间派生） | `upcoming`, `running`, `ended` |
| `registration_status` | `active`, `cancelled` |
| `language_key` | `cpp17`, `python3`, `java21`（仅 Linux 沙箱） |

Verdict 语义与方案 §8.1 一致：

- `run_state=FINISHED` 且 `verdict=null` 不允许出现（FINISHED 必带 verdict）。
- 未到终态时 `verdict` 字段为 `null`。
- `CE`：用户源码编译失败或触及编译资源限制；`SE`：评测基础设施/环境/数据配置错误，用户程序与编译失败不映射为 SE。
- `SKIPPED`：首个失败点之后未执行的测试点。
- go-judge 返回 `Accepted` 表示执行成功，Worker 随后执行答案比较产生 `AC/WA`。

---

## 3. 认证与账号

### 3.1 DTO

**User**

| 字段 | 类型 | 可空 | 说明 |
| --- | --- | --- | --- |
| `id` | string(bigint) | 否 | |
| `username` | string | 否 | 登录用，小写规范化后唯一，1–32 位 `[A-Za-z0-9_-]` |
| `nickname` | string | 否 | 展示名，1–32 字符 |
| `role` | `role` | 否 | |
| `status` | `account_status` | 否 | |
| `created_at` | string(RFC3339 UTC) | 否 | |
| `bio` | string \| null | 是 | 个人简介，最多 160 字符 |
| `organization` | string \| null | 是 | 学校 / 组织 / 班级，最多 64 字符 |
| `website` | string \| null | 是 | 个人主页 / GitHub 链接（仅 `http://` 或 `https://`），最多 200 字符 |
| `default_language` | string \| null | 是 | 默认编程语言 `language_key`，最多 32 字符 |
| `avatar_color` | `"sky" \| "indigo" \| "emerald" \| "amber" \| "rose" \| "violet" \| "slate"` \| null | 是 | 头像主色标识 |

**PublicProfile**（`GET /users/{username}`）

| 字段 | 类型 | 可空 |
| --- | --- | --- |
| `user` | User | 否 |
| `stats` | `PublicPracticeStats` | 否 |

**PublicPracticeStats**（全部字段始终存在）：`practice_solved` int、`practice_submissions` int、`practice_accepted` int、`last_ac_at` string **| null**（零通过为 null）。口径 = 公开已发布练习题 + 有效（effective）结果 + **普通启用账号（role=user 且 status=active）**；对管理员、禁用账号与不存在账号，公开个人页与公开统计统一返回 404。

**MeResponse**（全部字段非空）：`user: User` + `own_stats: PublicPracticeStats`（本人全部提交口径，含比赛上下文，与公开榜口径分开展示）。

### 3.2 接口

| 方法 | 路由 | 请求 | 成功 | 权限/说明 |
| --- | --- | --- | --- | --- |
| GET | `/auth/csrf` | — | 200 `{"csrf_token": string, "expires_at": string, "user_id": string \| null, "session_binding": string}` | 匿名可用；创建或复用预会话 |
| POST | `/auth/register` | `{username, password, nickname?, email?, challenge_id?, code?}` | 201 `{user: User, session_binding: string}` + 轮换 Cookie | 匿名；需 CSRF、限流。生产或启用邮箱时必须提交注册验证码，见 §3.4。 |
| POST | `/auth/login` | `{username, password}` | 200 `{user: User, session_binding: string}` + 轮换 Cookie | 匿名；需 CSRF；**先验密码**：错误统一 401 `INVALID_CREDENTIALS`，密码正确但账号禁用 → 403 `ACCOUNT_DISABLED`；限流 |
| POST | `/auth/logout` | — | 204 | 删除当前会话；需 CSRF |
| GET | `/auth/me` | — | 200 `{user, session_binding}` / 401 | |
| POST | `/auth/change-password` | `{current_password, new_password}` | 204 | 登录；撤销该用户全部会话（含当前），客户端回登录页 |
| POST | `/auth/reset-password/complete` | `{token, new_password}` | 204 | 匿名 + CSRF；令牌一次性，成功后撤销该用户全部会话 |
| GET | `/users/me` | — | 200 `MeResponse` | 登录 |
| PATCH | `/users/me` | `{nickname?, bio?, organization?, website?, default_language?, avatar_color?}` | 200 `MeResponse` | 登录；用户名不可修改，部分字段可置 `null` 清空 |
| GET | `/auth/sessions` | — | 200 `{items: ActiveSessionItem[], total}` | 登录；`Cache-Control: private, no-store`，仅返回未过期的本人会话（含 `is_current`） |
| DELETE | `/auth/sessions/others` | — | 200 `{revoked: int}` | 登录 + CSRF；撤销除当前会话外的全部本人会话 |
| DELETE | `/auth/sessions/{session_id}` | — | 204 | 登录 + CSRF；撤销本人非当前会话（不存在/非本人 404，指向当前会话 409 `CONFLICT`） |
| GET | `/users/{username}` | — | 200 `PublicProfile` / 404 | 公开；按资格过滤 |

认证响应的 `session_binding` 为当前 Cookie 会话的不可逆标识，仅比较归属，不能用于认证。轮换 Cookie 后标识改变。CSRF 响应同时给出所属 `user_id`（预会话为 `null`）。前端只接受原操作身份及会话匹配的令牌。会话读取禁止缓存。

密码规则：Argon2id（argon2-cffi，参数在 P1 按服务器负载标定并记录），最小 8 位。响应与日志不得出现密码、完整会话令牌、csrf_token（日志中会话与 attempt 材料使用专用摘要）。

管理员初始化与一次性重置凭据通过 CLI 交互命令完成（P1 交付），凭据发放的管理 HTTP 接口如下（P1 追加，[定稿]）。

### 3.3 管理员账号接口（P1 追加）

全部挂载于 `/admin/*`，**对非管理员（含匿名）一律 404**（§1.8），需 CSRF。

| 方法 | 路由 | 请求 | 成功 | 说明 |
| --- | --- | --- | --- | --- |
| GET | `/admin/users` | `?page&page_size&q?` | 200 `Page[User]` | 用户列表，按 id 升序，`q` 按用户名模糊匹配 |
| POST | `/admin/users/{user_id}/disable` | — | 200 `AdminUserActionResponse` | 置 `status=disabled` 并**撤销该用户全部会话** |
| POST | `/admin/users/{user_id}/enable` | — | 200 `AdminUserActionResponse` | 恢复 `status=active` |
| POST | `/admin/users/{user_id}/reset-credentials` | — | 200 `AdminResetCredentialsResponse` | 发放一次性重置令牌（默认 24h 有效），**响应中令牌仅展示一次**；配合 `POST /auth/reset-password/complete` 使用，成功后撤销全部会话 |

**AdminUserActionResponse**（全部非空）：`user_id` string(bigint)、`status` `active|disabled`。
**AdminResetCredentialsResponse**（全部非空）：`token` string、`expires_at` string(RFC3339 UTC)。
`user_id` 不存在或非数字 → 404 `NOT_FOUND`。CLI（`app.cli`）提供 `init-admin` / `disable-user` / `enable-user` / `issue-reset-token` 等价能力。

### 3.4 邮箱注册、绑定与找回

| 方法 | 路由 | 请求 | 成功 | 权限 |
| --- | --- | --- | --- | --- |
| GET | `/auth/email/status` | — | 200 `{verification_required: boolean, available: boolean}` | 公开；仅配置状态 |
| POST | `/auth/email/code` | `{email, purpose}` | 202 `{challenge_id: string(UUID), resend_after_seconds: int, expires_at: string}` | CSRF；`bind` 需登录，`register` 与 `reset` 可匿名 |
| GET | `/auth/email` | — | 200 `{email: string \| null, verified_at: string \| null}` | 仅本人 |
| POST | `/auth/email/bind` | `{email, challenge_id, code, current_password}` | 200 同邮箱查询 DTO | 当前账号、当前密码与绑定验证码均有效；仅首次绑定 |
| POST | `/auth/email/reset-password` | `{email, challenge_id, code, new_password}` | 204 | CSRF；撤销该用户全部会话并清除当前浏览器会话 Cookie |

- `purpose=register|bind|reset`。邮箱接受常见 ASCII 本地部分和 IDN 域名，去除首尾空白，域名转换为 ASCII，统一小写，不移除点或加号别名；验证后的地址全站唯一。账号迁移后原用户邮箱为 null，继续用用户名登录。邮箱不进入 User、公开资料、榜单、管理账号列表或请求日志。邮箱相关成功响应为 `Cache-Control: private, no-store`。
- 开启邮箱时，注册需同时提供邮箱、挑战 ID 与 8 位数字验证码。默认有效 10 分钟、每挑战最多 5 次错误尝试（包含绑定提交时的错误密码）；仅发起时的会话、邮箱和用途可消费。成功立即作废；同会话同地址同用途重发作废上一条。无效、过期、已消费、用途或会话不符以 422 `VALIDATION_ERROR` 返回；已验证地址冲突或账号已绑定为 409 `CONFLICT`。绑定时当前密码错误用 401 `INVALID_CREDENTIALS`。
- 找回申请对存在、禁用和未知地址使用同一 202 信封，只有启用、已验证的邮箱收到找回邮件。完成需验证码与新密码，发生密码变更后旧找回验证码即失效。成功不自动登录。管理员一次性恢复入口继续可用。
- 发码按 IP、全站和地址限制，默认每 IP 每小时 15 次、全站每小时 300 次、同地址跨用途 60 秒冷却且每小时最多 5 次。验码默认每 IP 每分钟 30 次。超限返回 429 `RATE_LIMITED` 与 `Retry-After`。邮件异步处理，202 表示已受理。生产强制验证；开发在未开启邮箱时保留原本地注册。邮件缺配置或限流存储不可用返回 503 `SERVICE_UNAVAILABLE`。

---

## 4. 题目、标签与语言

### 4.0 题面附件与精选题单

- 题面可用 `![说明](attachment:diagram.png)` 或 `[下载](attachment:data.txt)` 引用当前题目版本的附件。文件名使用 ASCII 字母、数字、点、下划线及连字符，最长 80 字符。每个版本最多 10 个文件，单文件最多 5 MiB，合计最多 15 MiB。PNG、JPEG、GIF、WebP 验证格式后可内嵌，其余允许类型以下载方式返回。
- `GET /problems/{slug}/attachments/{version_id}/{filename}` 仅返回当前公开发布版本的附件。`GET /contests/{contest_id}/problems/{label}/attachments/{version_id}/{filename}` 沿用比赛题面访问规则，只读取比赛绑定版本。`GET /admin/versions/{version_id}/attachments/{filename}` 仅管理员可用。资源不可访问返回 404，附件响应不缓存。
- 管理版本详情增加 `attachments` 元数据（`filename`、`size`、`is_image`）。统一发布请求可附 `attachments: {remove: string[], add: {filename, content_base64}[]}`。省略附件字段则继承编辑基准，增删与发布同事务。移除附件只影响新发布版本。
- `GET /featured-lists` 与 `GET /featured-lists/{list_id}` 为站内精选题单。详情按题目编号升序分页，按本人有效练习结果显示进度与下一道未通过题。匿名可读，其进度为空。仅公开已发布题目出现在详情和统计中。
- `/admin/featured-lists` 提供列表和创建，`/admin/featured-lists/{list_id}` 提供改名和删除。删除只移除题单和关联。管理题目详情返回 `featured_list_ids`，统一发布请求可提供该字段替换题目归属。题包 `problem.json` 可提供同一字段，最多 30 个互不重复的精选题单 ID，按十进制字符串发送。无效或不存在的编号导致整题发布或导入失败。个人题单接口继续按账号隔离。

### 4.1 DTO

**Tag**：`{id: string, name: string}`，两字段均非空。

**ProblemListItem**（`GET /problems`）

| 字段 | 类型 | 可空 | 说明 |
| --- | --- | --- | --- |
| `id` | string | 否 | |
| `slug` | string | 否 | URL 标识，唯一 |
| `title` | string | 否 | |
| `difficulty` | `difficulty` | 否 | |
| `tags` | Tag[] | 否 | |
| `accepted_count` | int | 否 | 公开练习有效 AC 提交口径（题库通过率分子） |
| `submission_count` | int | 否 | 公开练习已完成有效用户程序评测数，CE 计入，SE/待判不计 |
| `my_practice_status` | `solved\|attempted\|unattempted` | 是 | 当前登录账号的练习进度；匿名、预会话或无有效会话为 `null` |

**ProblemDetail**（`GET /problems/{slug}` 与比赛题面共用）

| 字段 | 类型 | 可空 | 说明 |
| --- | --- | --- | --- |
| `id` | string | 否 | |
| `slug` | string | 否 | |
| `title` | string | 否 | |
| `difficulty` | `difficulty` | 否 | |
| `tags` | Tag[] | 否 | |
| `statement_md` | string | 否 | Markdown 原文（保存与返回均为源文；HTML 清洗由前端统一渲染入口完成） |
| `input_spec_md` | string | 否 | |
| `output_spec_md` | string | 否 | |
| `hint_md` | string \| null | 是 | |
| `samples` | Sample[] | 否 | 有序，至少 1 条建议；可为 0（题目允许无样例） |
| `limits` | Limits | 否 | 生效值 |
| `checker` | `checker` | 否 | |
| `allowed_languages` | string[] | 否 | 站点当前启用且判题平台支持的 language_key 列表 |
| `version` | `{id: string, version_no: int, published_at: string}` | 否 | 受理提交所绑定版本的来源 |
| `visibility` | `problem_visibility` | 否 | 公开接口只返回 `public` |
| `status` | `problem_status` | 否 | 公开接口只返回 `published` |
| `context` | ContextInfo | 否 | 见下 |

**ContextInfo**：`{contest_id: string \| null, label: string \| null}`——练习题面两者均为 null；比赛题面两者均非空。全部字段非空（值可为 null）。**Sample**：`{ordinal: int, input: string, output: string, explanation: string \| null}`，除 `explanation` 外全部非空。样例是题面组成部分（公开），与隐藏测试数据无关。

**Limits**（每测试点）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `cpu_ms` | int | 默认 1000 |
| `wall_ms` | int | 默认 3000 |
| `memory_bytes` | int | 默认 268435456（256 MiB） |
| `output_bytes` | int | 默认 4194304（4 MiB） |

### 4.2 接口

| 方法 | 路由 | 查询/请求 | 成功 | 权限 |
| --- | --- | --- | --- | --- |
| GET | `/tags` | — | 200 `{items: Tag[]}` | 公开 |
| GET | `/problems` | `page, page_size, q, difficulty[], tag[], practice_status?, sort?, pick?` | 200 分页 `ProblemListItem` | 公开，仅 `public+published`；`practice_status` 需登录 |
| GET | `/problems/{slug}` | — | 200 `ProblemDetail` / 404 | 公开；私有/草稿/归档 → 404 |
| GET | `/languages` | — | 200 `{items: Language[]}` | 公开 |

`practice_status` 仅允许 `solved`、`attempted`、`unattempted`，与 `q`、`difficulty[]`、`tag[]` 取交集并在分页前过滤。匿名或预会话传合法值返回 401 `AUTH_REQUIRED`；失效会话返回 401 `SESSION_EXPIRED`；非法枚举返回 422 `VALIDATION_ERROR`。`GET /problems` 的 200 响应统一发送 `Cache-Control: private, no-store`。

`sort` 可选 `id_asc`（默认）、`id_desc`、`difficulty_asc`、`difficulty_desc`、`acceptance_asc`、`acceptance_desc`。在分页前排序；难度从简单到困难，暂无有效评测的题目按通过率排序时排在最后，同值按编号升序。`pick=true` 在过滤后的全集随机选一题，已登录时排除本人已通过的题，匿名时不检查个人进度。忽略页码与排序，返回至多一题（`page=page_size=1`），`total` 是候选总数。

**Language**（`GET /languages`）

| 字段 | 类型 | 可空 | 说明 |
| --- | --- | --- | --- |
| `language_key` | string | 否 | 如 `cpp17` |
| `display_name` | string | 否 | 如 `C++17` |
| `profile_version` | string | 否 | 语言 profile 版本标识 |
| `environment_version` | string | 否 | 固定真实工具链版本字符串（如 `g++ 13.3.0`、`Python 3.12.3`），与评测镜像一致，A3.1 验收页面显示一致 |
| `enabled` | bool | 否 | 站点级开关 |
| `source_max_bytes` | int | 否 | 默认 65536 |
| `defaults` | Limits | 否 | 该语言默认限制 |

Linux 判题支持 `java21`（Java 21）。代码入口为默认包中的 `Main` 类。站点启用的语言自动适用于所有新旧题目、比赛和试运行。每份提交仍固定到受理时的语言环境，既有提交和重判继续使用原配置。Windows 原生判题不启用此语言。

---

## 5. 提交（练习）

### 5.1 受理请求

`POST /submissions`，头：`Idempotency-Key`（必填）、`X-CSRF-Token`（必填），登录。

```json
{
  "problem_id": "12",
  "language_key": "cpp17",
  "source_code": "#include <bits/stdc++.h>..."
}
```

| 字段 | 类型 | 可空 | 说明 |
| --- | --- | --- | --- |
| `problem_id` | string | 否 | 必须是当前身份可见的 `public+published` 题目 |
| `language_key` | string | 否 | 必须为站点当前启用且判题平台支持的语言 |
| `source_code` | string | 否 | 非空白，最多 65536 UTF-8 字节且遵循语言限额，超限 413 `SOURCE_TOO_LARGE` |
| `problem_version_id` | string | 是 | 网页传当前题面 `version.id`。新请求与当前发布版本不符返回 409 `PROBLEM_VERSION_CHANGED`。省略或为 null 时兼容旧调用，沿用当前版本。同一已受理请求仍可按原幂等键重放，非空版本号参与哈希。 |

**202 响应 `SubmissionAccepted`**（幂等重放同形）：

```json
{
  "submission_id": "10001",
  "context": "practice",
  "problem_id": "12",
  "language_key": "cpp17",
  "state": "QUEUED",
  "verdict": null,
  "current_run_id": "20001",
  "generation": 1,
  "submitted_at": "2026-11-06T08:00:00.000Z",
  "location": "/submissions/10001"
}
```

**SubmissionAccepted 字段（幂等重放返回同表）**

| 字段 | 类型 | 可空 | 说明 |
| --- | --- | --- | --- |
| `submission_id` | string | 否 | |
| `context` | `submission_context` | 否 | |
| `problem_id` | string | 否 | |
| `language_key` | string | 否 | |
| `state` | `run_state` | 否 | 受理后为 `QUEUED` |
| `verdict` | `verdict` \| null | 是 | 受理时恒为 null |
| `current_run_id` | string | 否 | |
| `generation` | int | 否 | 受理时为 1 |
| `submitted_at` | string(毫秒精度 UTC) | 否 | DB 受理时刻；幂等重放返回原值 |
| `location` | string | 否 | 详情地址 `/submissions/{id}` |

受理顺序（方案 §7.1）：幂等查询（命中即返回原结果，跳过窗口校验）→ 提交入口短期序列化 → 题目/语言/配额/限流校验 → 读取数据库受理时刻写 `submitted_at` → 单事务写入 submission + judge_run(gen=1) + outbox → 202。

限流与配额默认值（均可配置）：每用户每 2 秒 1 次提交、每分钟最多 30 次；本人非终态 run 数 ≤ 5（`PENDING_LIMIT_REACHED`）；登录每 IP 每分钟 10 次、每账号每分钟 5 次；注册每 IP 每小时 5 次 [可逆]。

### 5.2 读取接口

**SubmissionSummary**（列表用，公开摘要字段）

| 字段 | 类型 | 可空 |
| --- | --- | --- |
| `id` | string | 否 |
| `user` | `{id, username, nickname}` | 否 |
| `problem` | `{id, slug, title}` | 否 |
| `contest_id` | string \| null | 是（practice 为 null） |
| `contest_label` | string \| null | 是 |
| `language_key` | string | 否 |
| `state` | `run_state` | 否 |
| `verdict` | `verdict` \| null | 是（未终态 null） |
| `effective_verdict` | `verdict` \| null | 是（重判期间展示上一有效结果） |
| `cpu_ms` | int \| null | 是（effective 或当前 run 的最大单点 CPU） |
| `memory_bytes` | int \| null | 是 |
| `is_official` | bool | 否 |
| `submitted_at` | string | 否 |

Summary **不含**：源码、编译日志、case 明细、`internal_error_code`、存储路径、隐藏输出。

| 方法 | 路由 | 查询 | 成功 | 权限 |
| --- | --- | --- | --- | --- |
| GET | `/submissions` | `page, page_size, problem_id?, user_id?/username?, language_key?, verdict?, context=practice, mine?` | 200 分页 `SubmissionSummary` | 默认仅展示普通账号的练习提交。公开访问仅见 `public+published`，普通用户额外可见自己的练习记录，管理员可查看普通账号的全部练习记录。登录后使用 `mine=true` 可查看本人练习提交，匿名使用该条件 → 401。比赛提交始终走比赛路由 |
| GET | `/submissions/{id}` | — | 200 `SubmissionDetail` | 本人或管理员，或（练习）公开题目的摘要级访问见下 |
| GET | `/submissions/{id}/source` | — | 200 `{submission_id, language_key, source_code}` | 仅本人或管理员，否则 404 |
| GET | `/submissions/{id}/runs` | — | 200 `{items: RunInfo[], page...}` | 仅本人或管理员（评测历史含 generation） |

`GET /submissions/{id}` 的授权矩阵：

- 匿名：仅返回普通账号的 `SubmissionSummary`（公开练习题），无 `case_results`、无编译日志。直接访问管理员的测试提交返回 404。
- 登录（非作者）：同匿名。
- 作者：完整 `SubmissionDetail`（含 `case_results`、`compile_log`、`source` 可读）。
- 管理员：完整 + `internal_error_code`、`attempt_token` 摘要等诊断字段。
- 比赛提交：按比赛上下文重新执行时间与资格检查；赛前对非管理员 404（题目私有性）。

管理员测试记录保存在数据库。管理员可在本人列表、已知提交详情或 `/admin/judge-runs` 查询。默认列表在统计总数和分页之前排除管理员，用户名与用户 ID 筛选遵循相同规则。

**SubmissionDetail** = SubmissionSummary 扩展：

| 字段 | 类型 | 可空 |
| --- | --- | --- |
| `problem_version` | `{id, version_no}` | 否 |
| `current_run` | RunInfo | 否 |
| `effective_run` | RunInfo \| null | 是（初判未完成为 null） |
| `rejudging` | bool | 否（current ≠ effective 且 current 非终态） |
| `case_results` | CaseResult[] | 否（当前目标 run 的逐点结果，空数组表示尚未执行；CE 时为空） |
| `compile_log` | string \| null | 是（仅本人/管理员；截断时 `compile_log_truncated=true`） |
| `compile_log_truncated` | bool | 否 |
| `internal_error_code` | string \| null | 是（仅管理员） |

**RunInfo**

| 字段 | 类型 | 可空 |
| --- | --- | --- |
| `id` | string | 否 |
| `generation` | int | 否（从 1 递增） |
| `state` | `run_state` | 否 |
| `verdict` | `verdict` \| null | 是 |
| `attempt_count` | int | 否（1..3，超出为 SE） |
| `queued_at` | string | 否 |
| `started_at` | string \| null | 是 |
| `finished_at` | string \| null | 是 |
| `max_cpu_ms` | int \| null | 是 |
| `max_memory_bytes` | int \| null | 是 |
| `total_cpu_ms` | int \| null | 是 |

**CaseResult**（不含任何输入/答案/沙箱输出）

| 字段 | 类型 | 可空 |
| --- | --- | --- |
| `ordinal` | int | 否（从 1 开始，按 manifest 顺序） |
| `case_id` | string | 否（如 `"001"`） |
| `verdict` | `verdict` \| null | 否（`null`=尚未执行，`SKIPPED`=已跳过，其余为该点实际结果） |
| `cpu_ms` | int \| null | 是 |
| `wall_ms` | int \| null | 是 |
| `memory_bytes` | int \| null | 是 |
| `exit_code` | int \| null | 是 |
| `signal` | int \| null | 是 |

轮询约定（前端）：每 2 秒，持续 60 秒后退避到 5 秒；`state=FINISHED` 终止；离开页面/隐藏/401 时停止。

---

### 5.4 练习评测进度流

`GET /submissions/{submission_id}/stream` 仅作者或管理员可读；匿名、其他账号、非练习提交或不存在统一 404。返回不缓存的 `text/event-stream`；每个 `progress` 事件的 JSON 为 `{ state, generation, completed, total }`。只统计当前运行已执行的测试点（不算 SKIPPED），无源码、用例数据、判定详情或内部 ID。客户端收到终态后通过既有详情接口读取判定；流不可用或超时则继续轮询。事件不持久化，数据库是唯一真相。比赛不使用该流。

## 6. 评测语义（current / effective / attempt / generation）

详见第 12 节状态机。接口层面：

- `current_run` = 当前目标评测（初判为 generation=1；每次重判 generation+1）。
- `effective_run` = 最近一次正式发布的有效结果；重判期间保持旧值，`rejudging=true`。
- 榜单与通过统计只读 `effective_run`；待判与 SE 统计读 `current_run`。

---

## 7. 比赛

### 7.1 DTO

**ContestListItem / ContestDetail**

| 字段 | 类型 | 可空 | 说明 |
| --- | --- | --- | --- |
| `id` | string | 否 | |
| `title` | string | 否 | |
| `description_md` | string | 否 | 清洗后 Markdown |
| `status` | `contest_status` | 否 | 管理状态。公开列表仅含 `published`；`cancelled` 比赛从列表隐藏，但以已知 id 直读仍返回 200（`status=cancelled`，题面/提交/榜单全部拒写），管理员可见全部 |
| `phase` | `contest_phase` | 否 | 派生：`now < start_at` → upcoming；`start_at <= now < end_at` → running；否则 ended |
| `server_time` | string | 否 | 数据库当前时间 |
| `start_at` / `end_at` | string | 否 | |
| `registration_open_at` / `registration_close_at` | string | 否 | 默认 `registration_close_at = end_at`，允许赛中报名 |
| `penalty_seconds` | int | 否 | 默认 1200 |
| `allowed_languages` | string[] | 否 | 兼容字段，返回站点当前启用且可用的语言 |
| `problem_count` | int | 否 | **赛前唯一可见的题目信息** |
| `registration` | `{registered: bool, status: registration_status} \| null` | 是 | 未登录为 null |
| `created_by` | string | 否 | |

**ContestProblemItem**：`{label: string, title: string, ordinal: int}`，三字段均非空。
**ContestProblemDetail**：`ProblemDetail`（同字段与可空性）+ `contest_id: string`（非空）+ `label: string`（非空），`context` 两字段同时非空。

**ContestStandingsEntry**

| 字段 | 类型 | 可空 |
| --- | --- | --- |
| `rank` | int | 否（竞赛排名 1、1、3） |
| `user` | `{id, username, nickname}` | 否 |
| `solved` | int | 否 |
| `penalty_seconds` | int | 否 |
| `last_ac_at` | string \| null | 是 |
| `pending_count` | int | 否 |
| `wrong_count` | int | 否（未通过题上的 WA/TLE/MLE/OLE/RE 总数） |
| `ce_count` | int | 否 |
| `se_count` | int | 否 |
| `problems` | `{label, status, attempts, penalty_seconds, first_ac_at}[]` | 否 |
| `status` | `active` \| `disabled` | 否（被过滤的禁用账号不出现在榜，管理端可查原因） |

`status` 取值（每题）：`pending`（无 AC 且有待判）、`solved`、`failed`（无 AC 且全部终态非待判）、`untouched`。

**ContestStandingsResponse**：`{items, page, page_size, total, generated_at, rule_version, provisional, pending_count, unresolved_system_errors}`。

- `phase` 为按本次请求数据库时间计算的比赛阶段。旧服务可省略。客户端在比赛结束且 `provisional=false` 时可以停止自动刷新。

- `rule_version`：V1 = `"acm-v1"`。
- `provisional=true`：存在 current run 未终态或存在未确认 SE。
- `unresolved_system_errors`：未被管理员确认的 SE 计数。
- `pending_count`：当前目标 run 未终态的正式提交数。

### 7.2 接口与权限矩阵

| 方法 | 路由 | 成功 | 权限与错误 |
| --- | --- | --- | --- |
| GET | `/contests` | 200 分页 `ContestListItem`（`status?` 过滤 phase） | 公开，仅已发布 |
| GET | `/contests/{id}` | 200 `ContestDetail` | 公开；draft → 404 |
| POST | `/contests/{id}/registration` | 201 `ContestDetail` | 登录 + CSRF；窗口外 409 `REGISTRATION_CLOSED`；重复 409；账号禁用 403；已取消 409 |
| DELETE | `/contests/{id}/registration` | 204 | 登录 + CSRF；仅 `registration_open_at <= now < start_at` 可取消，否则 409 `REGISTRATION_CLOSED`；未报名 404 |
| GET | `/contests/{id}/problems` | 200 `{items: ContestProblemItem[]}` | 见下方题面时间矩阵 |
| GET | `/contests/{id}/problems/{label}` | 200 `ContestProblemDetail` | 见下方题面时间矩阵 |
| POST | `/contests/{id}/submissions` | 202 `SubmissionAccepted` | 见 7.3 |
| GET | `/contests/{id}/submissions` | 200 分页 `SubmissionSummary` | 本人；管理员可加 `username?` 查全量；可用 `problem_label?` 按比赛题号过滤（在总数与分页之前）；赛前任何读取 → 403 `CONTEST_NOT_STARTED` |
| GET | `/contests/{id}/submissions/{submission_id}` | 200 `SubmissionSummary \| SubmissionDetail` | 本人或管理员；比赛/提交不匹配 404；比赛未开始 403（管理员 200） |
| GET | `/contests/{id}/submissions/{submission_id}/source` | 200 `SubmissionSource` | 本人或管理员；否则 404 |
| GET | `/contests/{id}/standings` | 200 `ContestStandingsResponse` | 已发布且 `now >= start_at` 可读；赛前 403 `CONTEST_NOT_STARTED` |

> 比赛提交不进入通用 `/submissions` 列表，也不能通过 `/submissions/{id}` 读取（统一 404）；详情、源码与轮询必须走比赛路由，避免绕过比赛题面权限。

**题面时间矩阵 [定稿，方案 §4.2 的细化]**

| 阶段 | 匿名 | 登录未报名 | 已报名 | 管理员 |
| --- | --- | --- | --- | --- |
| upcoming | 列表与详情 403 `CONTEST_NOT_STARTED` | 403 | 403 | 可读 |
| running | 401 `AUTH_REQUIRED` | 403 `CONTEST_NOT_REGISTERED` | 200 | 200 |
| ended | 401 `AUTH_REQUIRED` | 200（回顾） | 200 | 200 |

[已确认] 赛中未报名者不可见题面（403 `CONTEST_NOT_REGISTERED`，未登录 401 `AUTH_REQUIRED`）；赛后回顾要求登录，匿名 401 `AUTH_REQUIRED`。题目加入公开题库须管理员单独发布，比赛上下文不因此自动公开。

### 7.3 比赛提交

`POST /contests/{id}/submissions`，头：`Idempotency-Key`、`X-CSRF-Token`，登录。

```json
{"problem_label": "A", "language_key": "cpp17", "source_code": "..."}

```

校验顺序：

1. 当前目标比赛授权：身份/会话/CSRF（路由依赖）→ 比赛存在且非 draft/cancelled → 账号资格（赛中需有效报名，赛后登录即可）。任一步失败按契约拒绝，不返回原受理信息；命中已有记录时，不论初查、取得并发保护后的复查还是写入冲突回滚后的处理，都先走这一判定。
2. 幂等命中且 `request_hash` 不同 → 409 `IDEMPOTENCY_KEY_CONFLICT`，在读取原提交之前结束，响应只含冲突信息。`submit.contest` 作用域内同键跨比赛属于不同哈希，同样返回该冲突。
3. 幂等命中且 `request_hash` 相同 → 再校验历史提交归属与比赛关联，返回 202 原受理结果，**不校验比赛窗口、配额或语言当前状态**，也不写新的 submission/run/outbox/缓存代次。比赛取消时重放按 409 `CONTEST_CANCELLED` 拒绝；比赛草稿或历史提交不可读时按私有资源统一 404。
4. 资格：普通账号、`registration.status=active`（管理员测试提交可不报名，`is_official=false`）、题目属于该比赛、语言已在站点启用且判题平台支持。
5. 取得比赛配置所需锁 → 读取数据库 `clock_timestamp()` → 校验 `start_at <= submitted_at < end_at`，失败 409 `CONTEST_ENDED`。
6. 单事务写入 submission（`context=contest`、`is_official`、`submitted_at`）+ judge_run(gen=1) + outbox → 202。

`is_official`：普通账号正式提交 = true；管理员提交 = false（受理时写入并固定）。禁用账号不改变已有提交的 `is_official`，榜单按账号资格过滤。

截止边界用例（P5 关键测试，含在第 14 节样例）：

- `submitted_at == start_at` → 受理；`submitted_at == end_at` → 409。
- 锁等待跨越 `end_at` → 取锁后的数据库时间重新校验 → 409。
- 截止前受理、截止后才评测完成 → 正常计分。
- 截止后幂等重放已受理请求 → 202 原结果，计分不变。

---

### 7.4 管理端比赛接口（P5 追加）

管理路由统一先管理员资格（非管理员 404），再 Origin/CSRF 校验。

| 方法 | 路由 | 说明 | 成功 |
| --- | --- | --- | --- |
| POST | `/admin/contests` | 创建草稿比赛 | 201 `AdminContestDetail` |
| GET | `/admin/contests` | 全部比赛分页（含 draft/cancelled；`status?` 过滤管理状态） | 200 `Page[AdminContestSummary]` |
| GET | `/admin/contests/{id}` | 管理详情（含题目绑定与版本） | 200 `AdminContestDetail` |
| PATCH | `/admin/contests/{id}` | 编辑；`now >= start_at` 后 409 `CONTEST_STARTED`，`cancelled` 后 409 `CONTEST_CANCELLED` | 200 `AdminContestDetail` |
| POST | `/admin/contests/{id}/publish` | 发布前校验并锁定题目版本 | 200 `AdminContestDetail` |
| POST | `/admin/contests/{id}/cancel` | 取消；已取消幂等返回 | 200 `AdminContestDetail` |

**ContestWriteRequest（创建/编辑共用；编辑字段均可省略）**

| 字段 | 类型 | 可空 | 约束 |
| --- | --- | --- | --- |
| `title` | string | 创建时否 | 1–120 |
| `description_md` | string | 是 | 清洗由前端统一入口完成 |
| `start_at` / `end_at` | string | 创建时否 | `start_at < end_at` |
| `registration_open_at` | string | 创建时否 | `<= registration_close_at` |
| `registration_close_at` | string | 是 | 默认 `end_at`，且 `<= end_at` |
| `penalty_seconds` | int | 是 | 默认 1200，范围 0–7200 |
| `allowed_languages` | string[] | 是 | 旧客户端兼容字段，写入时忽略 |
| `problems` | `{problem_id, version_id, label}`[] | 创建时否 | label 1–8 位大写字母/数字且唯一；version 属于该题目且已发布、测试集完整 |

**题目绑定编号**：`problems[].problem_id` 与 `problems[].version_id` 按十进制字符串发送（例如 `"9223372036854775807"`），兼容旧客户端的 JSON 整数；允许范围 `1..9223372036854775807`。0、越界、负数或非十进制值返回 422 `VALIDATION_ERROR`。响应继续以字符串序列化，前端不得经 `Number` 转换。

**发布校验**：时间有序、报名窗有序、至少 1 道题、每个版本已发布且测试集非空、题目未被归档；失败 422 `VALIDATION_ERROR`（`details.errors[]`）。发布成功后 `status=published`，题目版本在比赛中固定；开始后任何配置修改返回 409 `CONTEST_STARTED`。

**AdminContestSummary / AdminContestDetail**：在 `ContestListItem` 基础上增加 `created_at`、`published_at`（可空）与 `problems`（仅 Detail）。

### 7.5 SE 人工确认（P5 追加）

`POST /admin/judge-runs/{run_id}/acknowledge-system-error`，body `{"reason": "..."}`（1–200 字符），需 CSRF。

- 仅 `verdict=SE` 的 run 可确认，否则 409 `NOT_SYSTEM_ERROR`；重复确认幂等更新原因。
- 保存 `acknowledged_by`、`acknowledged_at`、`reason`，原始 verdict 与 `internal_error_code` 保留。
- 200 `{run_id, acknowledged_by, acknowledged_at, reason}`；确认后比赛榜 `unresolved_system_errors` 减少并失效缓存。

---

## 8. 练习排行榜

`GET /rankings/practice`

查询：`page`、`page_size`、`include_zero`（默认 `true`，`false` 隐藏零通过用户 [可逆]）[已确认：零通过用户默认展示并列排后]。

**响应**：`{items, page, page_size, total, generated_at, rule_version, cache_hit}`，`rule_version` = `"practice-v1"`。

**PracticeRankingEntry**

| 字段 | 类型 | 可空 |
| --- | --- | --- |
| `rank` | int | 否（竞赛排名 1、1、3） |
| `user` | `{id, username, nickname}` | 否 |
| `solved` | int | 否 |
| `last_ac_at` | string \| null | 是（零通过为 null） |
| `practice_submissions` | int | 否 |
| `practice_accepted` | int | 否 |

计算口径（方案 §9.1）：

1. 仅 `context=practice`、当前 `public+published` 题目、`effective_run.verdict=AC`。
2. 每用户每题最多计一次；通过时间取该题**当前仍有效**的最早 AC 的 `submitted_at`。
3. `last_ac_at` = 各通过题通过时间的最大值。
4. 排序：`solved DESC, last_ac_at ASC`（null 视为最小，排在最后）；主排序完全相同 → 并列同 `rank`，竞赛排名；`user_id` 仅用于并列行稳定展示。
5. 过滤：`role=admin`、`status=disabled` 不入榜；零通过用户排在所有有通过者之后并列。
6. 触发重算：结果发布（重判）、题目归档/可见性变更、账号禁用、缓存重建。
7. 缓存一致性：缓存代次由共享 Redis 承载，写入使用版本化键；失效在数据库事务提交后推进代次，旧代计算结果不得成为当前缓存。旧格式缓存按未命中重建；Redis 不可用时回源 PostgreSQL（`cache_hit=false`），缓存写入/失效失败只影响陈旧窗口（不超过 TTL），不影响业务事实。

---

## 9. 健康检查

| 方法 | 路由 | 成功 | 失败 |
| --- | --- | --- | --- |
| GET | `/health/live` | 200 `{"status": "ok"}` | 进程级失败（一般不返回） |
| GET | `/health/ready` | 200 `{"status":"ready","checks":{"database":true,"redis":true}}` | 503 `SERVICE_UNAVAILABLE`，`details.checks` 为同形布尔结果；不含连接串与凭据 |

（2026-11-06 依 `P1_REMEDIATION_PLAN.md` §8 修订：修订前为 `{"status":"ok","checks":{"database":"ok","redis":"ok","queue":"ok"}}`、失败项字符串 `"fail"`；修订后对齐 P1 当前实现，`status=ready`、`checks` 为布尔值，队列运行检查在 P3 接入真实判题链路时扩展。）

---

## 10. 管理接口（最小集：版本与数据包）

全部位于 `/admin` 前缀（完整路径如 `/api/v1/admin/...`），要求 `role=admin`；**非管理员（含匿名）访问任何 `/admin/*` 路由统一返回 404 `NOT_FOUND`，不使用 403**（权限状态码冲突已收敛，见 §1.8）。全部写操作需 CSRF，重判另需 `Idempotency-Key`，并写审计日志（`actor_id, action, object_type, object_id, reason, request_id, summary, created_at`）。

**AdminProblemDetail**

| 字段 | 类型 | 可空 | 说明 |
| --- | --- | --- | --- |
| `id` | string | 否 | |
| `slug` | string | 否 | |
| `title` | string | 否 | |
| `difficulty` | `difficulty` | 否 | |
| `visibility` | `problem_visibility` | 否 | |
| `status` | `problem_status` | 否 | |
| `tags` | Tag[] | 否 | |
| `published_version` | AdminVersionSummary \| null | 是 | 尚未发布时为 null |
| `draft_version` | AdminVersionSummary \| null | 是 | 无草稿时为 null |
| `versions_count` | int | 否 | |
| `versions` | AdminVersionSummary[] | 否 | 全部版本摘要（详情返回完整列表，列表接口项为空数组） |
| `created_at` | string | 否 | |

**AdminVersionSummary**

| 字段 | 类型 | 可空 |
| --- | --- | --- |
| `id` | string | 否 |
| `version_no` | int | 否（从 1 递增） |
| `status` | `draft` \| `published` | 否 |
| `published_at` | string \| null | 是 |
| `test_suite_id` | string \| null | 是（草稿可未绑定；发布必填） |
| `change_note` | string \| null | 是 |
| `is_current` | bool | 否（是否为当前发布版本） |

**AdminVersionDetail**（草稿可编辑全文；发布后只读）

| 字段 | 类型 | 可空 |
| --- | --- | --- |
| `problem_id` | string | 否 |
| `statement_md` / `input_spec_md` / `output_spec_md` | string | 否（空模板时为空串） |
| `hint_md` | string \| null | 是 |
| `samples` | Sample[] | 否 |
| `limits` | Limits | 否 |
| `checker` | `checker` | 否 |
| `allowed_languages` | string[] | 否 |
| `test_suite_id` | string \| null | 是（同 AdminVersionSummary） |
| `change_note` | string \| null | 是 |
| `created_at` | string | 否 |
| `published_at` | string \| null | 是 |
| 其余版本级字段 | 同 AdminVersionSummary | — |

### 10.1 题目与版本

题目级字段（不进版本）：`title`、`slug`、`difficulty`、`visibility`、`tags`、`status`。
版本级字段（不可变快照）：题面三段、`hint_md`、`samples`、`limits`、`checker`、`test_suite_id`、`change_note`。

完整题面可写入 `statement_md`，旧版 `input_spec_md`、`output_spec_md` 可传空串，`hint_md` 可传 `null`。正文中单独一段的 `[[samples]]` 指定结构化样例的展示位置，省略时在文末展示，仅允许一个顶层独立段落标记。行内文字、引用、列表、表格等位置的标记和重复标记在保存、发布或导入时返回 422。行内代码与代码块中的符号作为字面文本。已发布的旧题面继续可读。样例说明支持清洗后的 Markdown 和 KaTeX。`samples` 继续作为复制和运行样例的数据来源。原有分栏题面按旧字段兼容展示。

正文可在任意顶层位置插入样例。每组为相邻的 `oj-sample-input`、`oj-sample-output` Markdown 围栏代码块，可再接一个 `oj-sample-note` 作为 Markdown 说明。输入、输出都允许为空，代码块结束分隔符前的一次换行属于围栏，额外空行保留。需要逐字保留特殊换行时，可用单个 `oj-sample-json` 围栏存放 `{input, output, explanation?}`。样例按正文顺序编号。块不闭合、顺序错误、嵌套、超过 20 组，或与 `[[samples]]` 混用均返回 422。管理写入由后端从题面派生 `samples`，同时发送该字段时须与派生结果一致。旧题仍按原标记或文末方式显示。

| 方法 | 路由 | 请求/说明 | 成功 |
| --- | --- | --- | --- |
| GET | `/admin/problems` | `page, page_size, q?, status?, visibility?, include_archived?`，含私有/草稿；默认包含归档，显式 `status` 优先 | 200 分页 |
| POST | `/admin/problems` | `{title, slug, difficulty, visibility, tags?}` | 201 `AdminProblemDetail`（创建首个草稿版本） |
| POST | `/admin/problems/import` | `multipart/form-data` 的 `file`（整题 ZIP） | 201 `ProblemImportResponse`（`{problem: AdminProblemDetail, report: ValidationReport}`，绑定测试集并发布 v1，默认公开） |
| POST | `/admin/problems/publish-batch` | `{items: [{problem_id, version_id}], visibility}`，批量首次发布 | 200 `PublishProblemBatchResponse` |
| POST | `/admin/problems/update-batch` | `{problem_ids: string[], action: "public" \| "private" \| "archive"}`，批量修改可见性或归档 | 200 `ProblemBatchUpdateResponse` |
| GET | `/admin/problems/{id}` | 含所有版本摘要、当前发布版本 | 200 |
| PATCH | `/admin/problems/{id}` | 题目级字段 | 200 |
| POST | `/admin/problems/{id}/publish` | `{base_version_id, base_version_status, problem: UpdateProblemRequest, version: UpdateVersionRequest}`；一次提交题目信息、题面及评测配置 | 200 `{problem: AdminProblemDetail, version: AdminVersionDetail}` |
| POST | `/admin/problems/{id}/versions` | `{change_note?}`；已有草稿 → 409 `NO_DRAFT_VERSION` 的反面：409 `DRAFT_ALREADY_EXISTS`；克隆当前发布版本，无发布版本则空模板 | 201 `AdminVersionDetail` |
| GET | `/admin/problems/{id}/versions` | 版本列表（`version_no, status, published_at, test_suite_id`） | 200 |
| GET | `/admin/versions/{id}` | 草稿可编辑全文；已发布版本只读 | 200 |
| PATCH | `/admin/versions/{id}` | 仅 `status=draft`，否则 409 `VERSION_NOT_DRAFT`；字段：版本级全部 | 200 |
| POST | `/admin/versions/{id}/publish` | 校验：测试集完整、至少 1 测试点、语言可用、最坏运行预算不超限；结构性失败 422 `VALIDATION_ERROR`（`details.errors[]`），预算超限 422 `BUDGET_EXCEEDED`（见下） | 200 `AdminVersionDetail`（`published_at`，此后不可变） |
| DELETE | `/admin/problems/{id}` | 归档语义（`status=archived`），历史引用保留 | 204 |

**发布前最坏运行预算（P3-R 追加，[定稿]）**：按站点启用且判题平台支持的语言计算实际生效限制

```text
worst_case_seconds =
    compile_wall_seconds
  + case_count * max(per_case_wall_ms of allowed languages) / 1000
  + overhead_seconds
```

- `compile_wall_seconds` 取 Worker 编译墙钟上限（默认 20s，每 attempt 编译一次）；`per_case_wall_ms` 为该语言在“版本 limits 未设置时回退到 language profile defaults”后的实际值；`overhead_seconds` 为请求/传输/调度余量（默认 5s）。
- `case_count` 取绑定测试集的实际测试点数；站点暂未启用任何语言时，使用题目单点墙钟限制估算。
- `worst_case_seconds > JUDGE_TOTAL_BUDGET_SECONDS`（默认 180s）时返回 422 `BUDGET_EXCEEDED`，管理员需下调 `limits.wall_ms`、减少测试点或受控提高该配置；不自动修改版本数据。
- **已有发布题目**不做追溯校验：已发布版本保持只读可访问、历史提交与重判仍按原版本执行；新建草稿版本在下一次 publish 时按上述规则校验。若历史版本超出预算，重判可能以 SE 结束，需管理员评估后发布新版本或受控提高预算。

状态转换：`draft → published`（publish 后禁止 PATCH，违者 409 `VERSION_NOT_DRAFT`）。题目 `status`：`draft → published → archived`，发布仅通过版本 publish 联动（首个版本发布时题目转 `published`）。

单页发布入口按管理端统一权限、Origin 和 CSRF 校验保护。`base_version_id` 为正 bigint 的十进制字符串，`base_version_status` 为 `draft` 或 `published`。服务端加锁后复核基准仍为该题当前草稿（若有），否则为当前发布版本。基准变化返回 409 `PROBLEM_EDIT_CONFLICT`，归档返回 409 `PROBLEM_ARCHIVED`。有草稿时在该草稿上应用编辑，无草稿时从当前发布版本建立新快照。题目信息、版本校验及发布在同一事务完成，失败时已发布内容、题目信息与已有草稿均保持原状。测试数据先由 §10.2 上传，只有发布成功时才切换评测快照上的绑定。历史提交和比赛保留原版本 ID。

批量首次发布受管理端统一权限、Origin 和 CSRF 校验保护。每次提交 1–100 道题，题目 ID 不得重复，编号使用十进制字符串（兼容 JSON 整数），范围 `1..9223372036854775807`。请求结构校验失败返回 422，任何题目均不写入。

- `visibility` 必填。可选值为 `keep`（保留每题当前可见性）、`public`、`private`。可见性与该题的首次发布在同一事务写入。
- 每道题锁定并复核指定的草稿版本归属、题目仍未发布且未归档，再执行单题发布的所有校验和审计。修改已发布题目的版本沿用单题发布入口。
- 成功与业务失败按请求顺序返回 `{items: [{problem_id, version_id, error}]}`。`error=null` 表示该题发布成功，否则为 `{code, message, details}`。不存在的题目或不属于该题的版本为 `NOT_FOUND`，已经发布或已归档的题目为 `PROBLEM_NOT_DRAFT`，其余校验沿用单题发布错误。逐题提交，失败项不影响其他题目。请求异常中断时，已提交的题目保留，调用方应刷新列表确认状态。

批量修改同样受管理员、Origin 和 CSRF 校验保护。一次接收 1–100 个不重复的正 bigint 编号，按十进制字符串发送，兼容 JSON 整数。结构校验失败返回 422 且不写入。已发布题目改为公开或私有后应用到公开题库，草稿仅更新其可见性设置。归档与单题删除语义一致，保留历史引用，已归档题目可以重复归档，修改其可见性返回 `PROBLEM_ARCHIVED`。结果按请求顺序返回 `{items: [{problem_id, error}]}`，其中 `error=null` 表示成功，不存在的题目返回该项 `NOT_FOUND`。逐题加锁、审计并提交。若请求中断，已提交项保留，调用方应刷新核对状态。

### 10.2 数据包上传与验证

`POST /admin/problems/{id}/test-suites`，`multipart/form-data`，字段 `file`（ZIP），需 CSRF。**受理**语义 [定稿]：同步完成校验后返回报告，成功为 201，失败为 422/413（不用 202，避免“受理后无报告”的歧义；A2 验收按报告断言）。

成功 201：

```json
{
  "test_suite_id": "ts_01JBC8...",
  "report": {
    "ok": true,
    "case_count": 2,
    "file_count": 4,
    "total_bytes": 42,
    "content_hash": "sha256:...",
    "manifest": {"format_version": 1},
    "errors": [],
    "warnings": []
  }
}
```

**ValidationReport 字段（成功与失败报告同结构）**

| 字段 | 类型 | 可空 |
| --- | --- | --- |
| `ok` | bool | 否 |
| `case_count` | int | 否 |
| `file_count` | int | 否（计入测试集的文件数） |
| `total_bytes` | int | 否（真实解压字节） |
| `content_hash` | string | 否（`sha256:` 前缀，包内容指纹） |
| `manifest` | `{format_version: int} \| null` | 是（manifest 解析失败时为 null） |
| `errors` | `{code, message, path?}[]` | 否（可为空数组） |
| `warnings` | `{code, message, path?}[]` | 否（可为空数组） |

- `test_suite_id` 为不透明字符串，不暴露存储路径。
- 失败 422 `TEST_SUITE_INVALID`：`details.errors = [{code, message, path?}]`，错误码见 13.4。
- 大小超限 413 `UPLOAD_TOO_LARGE`（ZIP 100 MiB、解压总量 512 MiB、单文件 16 MiB；文件数 2000、测试点 500 超限用 422 `TEST_SUITE_INVALID` 的 `TOO_MANY_*`）。
- `GET /admin/test-suites/{id}` → 200 同结构报告。
- 版本通过 `PATCH /admin/versions/{id}` 的 `test_suite_id` 字段引用数据包。发送范围 `1..9223372036854775807` 的十进制字符串，兼容既有 JSON 整数，`null` 可解除草稿绑定。上传成功但未引用且超宽限期后按孤立内容回收（P2）。
- 题包、版本和比赛的旧写入字段 `allowed_languages` 仍可传入字符串列表，内容会被忽略。已有数据库中的语言列表不参与授权。发布预算按站点当前启用且判题平台支持的语言估算；已有提交和重判继续使用原绑定的语言环境。
- Worker 只读访问私有测试数据卷，读取接口按 `storage_key` 受控提供。

### 10.2.1 整题 ZIP 导入

导入失败的 `details.errors` 尽量定位到 ZIP 内的文件或 `problem.json` 字段（数组以零基下标显示）。预算超限保留已有估算字段，并附说明单点耗时和测试点数两种调整方式的错误明细。HTTP 状态与顶层错误码沿用既有契约。

整题包的文件结构及 `problem.json` 规范见 [整题导入规范](PROBLEM_PACKAGE.md)。仅管理员可使用，写操作核验 CSRF。服务端先校验 ZIP、元数据、题面和测试点，再在存储写锁中落位测试内容，同一数据库事务创建题目、版本、测试集与审计，并通过 §10.1 的发布校验发布首版。默认可见性为 `public`，ZIP 明确声明 `"visibility": "private"` 时发布为私有题。请求编号可用时照用；被占用时按数字尾缀递增并跳过已占用编号，保留原有数字位宽，或在无数字尾缀时依次追加 `-2`、`-3`。必要时截短前缀以满足 64 字符上限。数据库唯一约束保证并发导入分配不同编号，`problem.slug` 返回实际分配的编号，旧题目和版本保留。文件或配置无效返回 422 `TEST_SUITE_INVALID` 及 `details.errors[{code,message,path?}]`，超限返回 413 `UPLOAD_TOO_LARGE`。发布校验失败沿用 §10.1 的错误并回滚本次写入。

整题 ZIP V1 可在 `statement.md` 写完整题面，省略 `problem.json` 中的 `input_spec_md`、`output_spec_md` 和 `hint_md`。旧包中的分栏字段仍可导入。

ZIP 根目录可附 `README.md` 供作者和 AI 阅读，使用 UTF-8 且最多 256 KiB。说明文件不进入题面、测试集或内容指纹。

### 10.3 单次重判

`POST /admin/submissions/{id}/rejudge`，头：`X-CSRF-Token`、`Idempotency-Key`（必填，scope=`rejudge`）。

请求体：`{"reason": string | null}`（`reason` 可空，非空时 1–200 字符，参与幂等哈希与审计）。

**202 `RejudgeAccepted`**

| 字段 | 类型 | 可空 | 说明 |
| --- | --- | --- | --- |
| `submission_id` | string | 否 | |
| `previous_generation` | int | 否 | 本次重判前的当前目标代（初判后首次重判为 1） |
| `generation` | int | 否 | 新代 = `previous_generation + 1` |
| `run_id` | string | 否 | 新 run |
| `state` | `run_state` | 否 | 恒为 `QUEUED` |
| `effective_run_id` | string \| null | 是 | 重判期间保持的旧有效结果；初判未完成为 null |
| `queued_at` | string(毫秒精度 UTC) | 否 | |
| `location` | string | 否 | `/submissions/{id}` |

规则：

- 前置：提交存在（否则 404，私有上下文按上下文权限），**当前目标 run 已到 `FINISHED`**；未到终态 → 409 `REJUDGE_IN_PROGRESS`（并发重判请求在 submission 行锁后串行，成功的 generation 严格单调唯一 [已确认]）。
- 事务内：锁 submission 行 → 新建 run（generation+1，绑定原 `problem_version_id` 与 `language_profile_id`，`state=QUEUED`）→ 更新 `current_run_id`（`effective_run_id` 不变）→ 写 outbox → 写审计 → 返回 202。
- 幂等：相同 `(admin_user, scope=rejudge, key)` 且哈希一致 → 返回原 202 响应体；哈希不一致 → 409 `IDEMPOTENCY_KEY_CONFLICT`。
- 发布语义遵循 §12.4：新代正常完成 → 原子切换 `effective_run_id`；新代最终 SE → 保留旧有效结果并标注本次重判失败。

### 10.4 沙箱健康（P3 追加，[定稿]）

`GET /admin/judge-health`，管理员；非管理员（含匿名）统一 404 `NOT_FOUND`（§1.8）。只读，不要求 CSRF。

**200 `JudgeHealth`**

| 字段 | 类型 | 可空 | 说明 |
| --- | --- | --- | --- |
| `status` | `"ok"` \| `"unavailable"` | 否 | 仅反映 go-judge REST 可达性与鉴权结果 |
| `version` | string \| null | 是 | 锁定的 go-judge 构建版本（如 `v1.14.0`） |
| `latency_ms` | int \| null | 是 | 探测耗时（毫秒） |
| `checked_at` | string(毫秒精度 UTC) | 否 | 探测时刻 |
| `error` | string \| null | 是 | 不可用时的可公开诊断（不含内部秘密） |

该接口不替代 `/health/ready`；`ready` 仅表示应用依赖（数据库/Redis）就绪。

### 10.5 运维概览与诊断（P6 追加）

全部要求管理员；非管理员（含匿名）统一 404 `NOT_FOUND`。只读接口不要求 CSRF。

`GET /admin/overview` → 200 `AdminOverview`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `generated_at` | string(毫秒 UTC) | 数据库时钟 |
| `queue.pending_runs` | int | 当前目标 run 未终态的提交数 |
| `queue.queued_runs` | int | 当前目标 run 为 `QUEUED` |
| `queue.running_runs` | int | `COMPILING`/`RUNNING` |
| `queue.retrying_runs` | int | `QUEUED` 且 `attempt_count > 0` |
| `queue.unpublished_outbox` | int | `published_at IS NULL` 的发件箱事件 |
| `queue.oldest_queued_seconds` | int \| null | 最久 `QUEUED` 已等待秒数（数据库时间） |
| `queue.unacknowledged_system_errors` | int | 当前 run 为 `SE` 且未确认 |
| `recent_system_errors` | `{run_id, submission_id, internal_error_code, finished_at}[]` | 最近 5 条 SE |
| `judge` | `{status, version, latency_ms, error}` | 短超时 go-judge 探测，字段同 §10.4 |

`GET /admin/audit-logs`：`page, page_size, action?, actor_id?, object_type?, object_id?, since?, until?` → 200 分页 `AuditLogItem`。`AuditLogItem` 含 `id, actor_id, actor_username, action, object_type, object_id, reason, request_id, summary, created_at`。

`GET /admin/judge-runs`：`page, page_size, state?, verdict?, submission_id?, contest_id?` → 200 分页 `JudgeRunItem`。字段含 `id, submission_id, contest_id, user_id, problem_id, generation, state, verdict, attempt_count, internal_error_code, queued_at, started_at, finished_at, heartbeat_at, lease_expires_at, se_acknowledged_at`。

### 10.6 受限批量重判（P6 追加）

`POST /admin/rejudge-batches`，头：`X-CSRF-Token`、`Idempotency-Key`（必填，`scope=rejudge.batch`）。

请求体：`{"submission_ids": string[], "reason": string | null}`。`submission_ids` 非空、去重、单次上限 `BATCH_REJUDGE_MAX_ITEMS`（默认 50），超限或重复 → 422 `VALIDATION_ERROR`；`reason` 非空时 1–200 字符。管理端另有分钟级限流（默认 10 次/分钟）→ 429 `RATE_LIMITED`。

**编号范围 [P6-R]**：`submission_ids` 的每个元素必须规范化后落在 PostgreSQL `bigint` 正数范围 `1..9223372036854775807`。`0`、负值、超出上限、非十进制整数一律 422 `VALIDATION_ERROR`，`details.fields` 指向 `submission_ids`；该校验发生在任何业务查询、批次写入与限流计数之前，合法与越界混排时整批拒绝、无部分落库、不消耗限流配额。范围内的不存在编号仍按单项 `NOT_FOUND` 处理（部分成功语义不变）。

**处理顺序 [P6-R]**：结构校验（含编号范围）→ 按 `(admin, rejudge.batch, key)` 查幂等记录（同哈希 200 返回原 JSON，异哈希 409 `IDEMPOTENCY_KEY_CONFLICT`）→ 取得每管理员、每作用域事务锁后复查 → 运行时批量上限 `BATCH_REJUDGE_MAX_ITEMS` → 分钟限流 → 创建新批次。**重放不执行运行时上限与限流**：配额已用尽时同键同内容重放仍为 200，且不新增批次、run、outbox、审计或限流计数；只有真正的新批次才计费并推进缓存代次。并发同键请求在锁内复查后复用同一批次，两次均返回 200。

行为：按提交 ID 升序逐条加锁，保持 submission → run 锁序；逐条复用 §10.3 的重判规则。每项独立 savepoint，失败项记录 `NOT_FOUND`、`REJUDGE_IN_PROGRESS` 或 `REJUDGE_CONFLICT`，成功项创建 `generation+1` 的 `QUEUED` run 并写 outbox。批次、逐项结果、审计与幂等记录同事务提交；提交后按受影响比赛推进榜单代次。

**200 `BatchRejudgeResponse`**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `batch_id` | string | |
| `status` | `"completed"` | 同步完成 |
| `total` / `succeeded` / `failed` | int | |
| `items` | `{submission_id, status: "accepted"\|"failed", run_id?, generation?, error_code?, error_message?}[]` | 按请求顺序 |
| `created_at` / `finished_at` | string(毫秒 UTC) | |

`GET /admin/rejudge-batches/{id}` → 200 同结构，用作进度与结果查询；不存在 404。

### 10.7 榜单重建（P6 追加）

- `POST /admin/rankings/practice/rebuild` → 200 `RebuildResponse`
- `POST /admin/contests/{id}/standings/rebuild` → 200 `RebuildResponse`；比赛不存在 404

`RebuildResponse`：`{scope: "practice"|"contest", contest_id: string|null, entries: int, rebuilt_at: string(毫秒 UTC)}`。从 PostgreSQL 事实重算并覆盖 Redis 缓存；写审计 `rankings.rebuild`。可重复执行。

### 10.8 数据保留与清理（P6 追加，CLI）

`app.cli cleanup [--dry-run]` 按保留期清理过期会话、编译日志与审计记录；`app.cli gc-test-data` 回收临时文件与孤立测试集。两者可重复执行，`--dry-run` 仅统计。

---

### 10.9 系统设置与邮件服务

- `GET /admin/settings/smtp` 返回 `SmtpSettingsResponse`。包含 `source`（`environment` 或 `database`）、`host`、`port`、`security`、`username`、`sender`、`password_set`、`key_ready`、`verification_required`、`configured`。从未保存过时显示环境配置。所有读取响应使用 `Cache-Control: private, no-store`。
- `PUT /admin/settings/smtp` 保存 `host`、`port`、`security`、`username`、`sender` 和可选 `password`，返回同一视图。后台配置仅支持 STARTTLS 或 TLS 及端口 465、587、2525，连接仅允许公网 SMTP。保留已有授权码时，地址、端口、加密方式和用户名必须相同；清空用户名表示不认证。缺少验证码密钥返回 503，表单无效返回 422。保存内容加密落库，审计不记录凭据。
- `POST /admin/settings/smtp/test` 请求 `{recipient}`，通过当前生效配置投递一封测试邮件，SMTP 接收后返回 204。限流返回 429，配置缺失、连接或投递失败返回 503，响应不回显 SMTP 原始错误。写操作沿用管理员资格、CSRF 和 Origin 校验。
- 邮件设置保存即生效。验证码开关沿用部署规则，生产注册始终要求邮箱验证。后台和公开响应均不返回授权码或验证码密钥。

## 11. 后续阶段追加点

以下接口在对应阶段追加到本契约并保持同样格式，P0 不定稿细节：

- P1：`/admin/users*`（禁用、一次性重置凭据发放、会话撤销）；管理员初始化走 CLI 交互命令，不提供 HTTP 接口。
- P3：`GET /languages` 的环境版本字段实值（§4.1）、`/admin/judge-health`（§10.4）——已实现。
- P4：`GET /users/{username}/solved`（个人页去重通过题目，§11.1）；编辑草稿仅保存在浏览器 `localStorage`（键含用户/题目/语言/上下文），不新增服务端接口——已实现。
- P6：`GET /admin/overview`、`GET /admin/audit-logs`、`GET /admin/judge-runs`、`POST /admin/rejudge-batches`、榜单重建与清理——已在 §10.5–10.8 定稿。
- P7：压测与容量口径写入 `DELIVERY_REPORT.md`。

### 11.1 个人页去重通过题目（P4 追加）

`GET /users/{username}/solved`：公开；目标账号资格与 §3.1 公开统计一致（**role=user 且 status=active**）；管理员、禁用账号、不存在账号统一 404 `NOT_FOUND`。匿名、本人、其他用户与管理员调用同一公共入口时均按目标账号资格判断；`/users/me` 不受此限（管理员与普通用户均可读取本人资料与全量统计）。

**200 `SolvedProblemsResponse`**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `items` | `SolvedProblemItem[]` | 按首次有效 AC 时间降序、problem_id 升序 |
| `total` | int | 去重后的通过题数 |

`SolvedProblemItem`：`id` string(bigint)、`slug` string、`title` string、`first_ac_at` UTC 毫秒时间。口径 = practice 上下文 + 当前 public/published 题目 + `effective_run.verdict=AC`，每题取最早有效 AC 的 `submitted_at`。

### 11.2 本人提交日历

`GET /users/me/activity` 需要登录，仅返回当前账号的每日提交数，成功响应带 `Cache-Control: private, no-store`。普通账号与管理员可查看本人数据。公开主页不提供此数据。按 UTC+08:00 的自然日统计含今天在内的最近 365 天。

**200 `SubmissionActivityResponse`**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `start_date` | string(date) | 起始日，含该日，格式 `YYYY-MM-DD` |
| `end_date` | string(date) | 截止日，含该日，格式 `YYYY-MM-DD` |
| `days` | `SubmissionActivityDay[]` | 按日期升序，仅包含有提交的日期；无记录时返回空数组 |

`SubmissionActivityDay` 含 `date` string(date) 与 `submissions` 正整数。以 `submitted_at` 为准，受理的练习和比赛提交均计入，每条提交计一次，重判不增加提交数。

### 11.3 公开练习题解

| 方法 | 路径 | 权限与响应 |
| --- | --- | --- |
| GET | `/problems/{slug}/solutions` | 可匿名读取。支持 `page` 与 `page_size`，默认 1 和 10，每页最多 20 项，按 ID 降序 |
| PUT | `/problems/{slug}/solutions/me` | 已登录且该题有本人有效练习 AC。提交 `{title, body_md}`，创建或更新本人唯一题解，返回 200 |
| DELETE | `/problems/{slug}/solutions/{id}` | 作者或管理员删除，返回 204。其他用户、编号或所属题不匹配返回 404 |

只开放给当前公开且已发布的练习题。私有、草稿、归档或不存在的题均返回 404 `PROBLEM_NOT_PUBLISHED`。隐藏禁用账号的题解。写入使用既有 CSRF 检查；无有效练习 AC 返回 403 `FORBIDDEN`。标题 1–100 字符，正文为 1–12000 字符的 Markdown，均拒绝纯空白。

`SolutionItem` 含 `id` 字符串、`title`、`body_md`、`author`（`id`、`username`、`nickname`、`role`）、`created_at` 和 `updated_at`。列表是分页信封，另含 `can_write` 布尔值，以及当前账号的 `my_solution`（可空）。列表和写入响应使用 `Cache-Control: private, no-store`。题解独立于源码接口、判题与比赛题面。

### 11.4 我的题单与收藏

接口前缀为 `/users/me/problem-lists`，仅当前登录账号可访问，写入沿用 CSRF。成功响应带 `Cache-Control: private, no-store`。其他账号的题单 ID 与不存在统一为 404。

| 方法与后缀 | 行为 |
| --- | --- |
| GET 空 | 200 `{items: StudyListSummary[]}`，默认收藏置顶 |
| POST 空 | 201 `StudyListSummary`。传入 `{name, problem_id?}`，可在同一事务创建题单并加入首题 |
| GET `/{list_id}` | 200 `StudyListDetail`，含分页题目、题单摘要和整道题单的下一道未通过题 |
| PATCH `/{list_id}` | 204，`{name}` 重命名自建题单 |
| DELETE `/{list_id}` | 204，删除自建题单及其成员关系 |
| GET `/membership/{problem_id}` | 200 `{items: [{id,name,added}]}`，返回每个题单对该题的勾选状态 |
| PUT / DELETE `/{list_id}/problems/{problem_id}` | 204，幂等添加或移除关联 |

`list_id` 为字符串，默认收藏固定为 `favorites`，自建题单使用 bigint 字符串。题单名去除首尾空白后为 1–40 字符，按账号去重。重名及尝试改名或删除默认收藏返回 409 `CONFLICT`。默认收藏第一次加入题目时持久化。一个题目可加入多个题单，操作只更新目标题单的关联。

`StudyListSummary` 含 `id,name,total,solved`。详情含 `list`、`items`、`total,page,page_size`、`next_problem`。题目项含 `id,slug,title,practice_status`，编号按字符串传输。题目按加入时间降序、ID 降序；下一题取整份题单中排序最靠前的未通过题，全通过或空题单时为 null。资格和进度依据当前公开、已发布练习题和本人练习提交的 `effective_run_id`。题目被归档或转私有时退出展示与统计，保留题单关系；重新公开可恢复。添加不存在、私有、草稿或归档题返回 404。

### 11.5 继续做题

题库 `GET /problems` 支持重复参数 `ids`，最多 20 个正十进制 bigint ID，与原有公开资格和筛选取交集。用于按稳定题目身份批量查回当前 Slug。

`GET /problems` 支持重复查询参数 `slugs`，最多 20 个题目编号。该条件与现有条件取交集，仍仅返回公开、已发布题目。个人中心用它恢复当前浏览器已有练习草稿的题名和链接。源码和最近编辑时间留在本机，按账号隔离；此前保存的非模板草稿也可读取。

### 11.6 练习题试运行

- `POST /problems/{slug}/trial-runs` 仅本人登录后可调用，写入核验 CSRF。请求为 `{language_key,source_code,mode,custom_input?,sample_ordinal?,problem_version_id?}`，其中 `mode` 为 `samples` 或 `custom`。样例从当前公开题的发布版本读取。样例模式指定正整数 `sample_ordinal` 时只运行该公开样例并返回其原编号，省略时运行全部公开样例。指定不存在的编号或在自定义模式传入样例编号时返回 422 `VALIDATION_ERROR`。自定义输入允许为空，最多 16 KiB UTF-8。语言、源码、题面版本、题目公开资格与练习提交一致。比赛正式提交也适用源码非空白和字节上限校验。每账号每分钟最多 6 次。受理返回 202 `{id}`。
- `GET /trial-runs/{id}` 返回本人的试运行状态，`id` 为 UUID；其他用户、过期或不存在返回 404。成功响应带 `Cache-Control: private, no-store`。状态包括 `QUEUED`、`RUNNING`、`FINISHED`、`COMPILE_ERROR`、`FAILED`。结果保留约 10 分钟。
- 排队最迟在受理后 85 秒开始，开始执行后总预算为 90 秒。过期状态按 `FAILED` 返回，迟到的 Worker 结果不可覆盖终态。结果保留期独立于等待与执行预算。
- 返回输入、实际输出、标准错误、耗时与状态。样例额外返回预期输出并沿用题目比较器，预览读取各字段的前 8 KiB 原始字节并标记截断。判题 Worker 以低于正式评测的队列优先级处理试运行，单点墙钟最高 3 秒、输出最高 64 KiB。试运行不写正式提交或榜单。

---

## 12. 核心对象关系与状态机 [定稿]

### 12.1 关系

```text
problem 1 ──< problem_version n（发布后不可变）
problem.published_version_id ──> problem_version（当前发布版本）
contest_problem.problem_version_id ──> problem_version（比赛锁定版本）
test_suite 1 ──< test_case n；problem_version.test_suite_id ──> test_suite

submission n ──> problem_version（受理时绑定，不可变）
submission n ──> language_profile（受理时绑定，不可变）
submission 1 ──> judge_run current_run_id（当前目标代）
submission 1 ──> judge_run effective_run_id（最近有效发布代，可空）

judge_run 1 ──< judge_case_result n（(run_id, test_case_id) 唯一）
judge_run 1 ──< outbox_event n（(run_id, dispatch_seq) 唯一）
```

### 12.2 题目版本状态转换

```text
(创建) ──> draft ──publish──> published（不可变） ──题目归档──> 仍为 published，题目 status=archived
             │
             └──编辑──> 仍为 draft（可反复 PATCH）
```

- 修改已发布内容 = `POST /admin/problems/{id}/versions` 创建新 draft → 编辑 → publish。
- 练习新提交绑定当前 `published_version_id`；历史提交保留受理时版本；比赛题目绑定创建/发布比赛时选定的版本，开始后锁定。
- 重判固定使用原提交的 `problem_version_id` 与 `language_profile_id`。

### 12.3 评测运行状态机

```text
受理/重判(事务内)
   └─> QUEUED (generation=n, attempt_count=0, attempt_token=null, outbox dispatch_seq=1)
         │  Worker 领取：attempt_count+1，attempt_token=新随机值，租约 60s，条件更新
         ▼
     COMPILING ──编译成功/无需编译──> RUNNING ──全部点完成/首个失败──> FINISHED
         │                            │                                 ▲
         │编译失败(用户代码)           │逐点写入(条件：run_id+attempt_token│ 结算 verdict
         └────────────────────────────┴── 匹配且 current_run 未变) ──────┘

租约过期/心跳失效：Dispatcher 条件更新撤销旧 attempt_token → QUEUED（backoff，attempt_count 保持已领取次数）
attempt_count 达到 MAX_ATTEMPTS=3 且第 3 次 attempt 以基础设施错误失败 → FINISHED + verdict=SE（internal_error_code 保留）
```

**第三次 attempt 语义 [定稿，对齐方案 §7.3“每代评测最多执行 3 个 attempt，包含首次执行”]**：

1. `attempt_count` = **已领取次数**（0 = 从未领取；领取即 +1，取值 1..3），一个 run 最多被领取 3 次。
2. 第 1、2 次 attempt 遇**可重试的基础设施/环境错误**（go-judge 不可达、租约丢失、消息丢失、节点重启）→ 置回 `QUEUED`，`next_attempt_at = now + backoff`（带上限的退避与抖动），创建新 outbox 行；`attempt_count=2`、`=3` 的领取条件为 `attempt_count < 3`。
3. 第 3 次 attempt 仍以基础设施错误失败 → 置 `FINISHED + verdict=SE`，**不再有第 4 次领取**，`attempt_count=3`，`internal_error_code` 保留可诊断错误码，写 SE 审计。
4. **确定性数据/配置错误**（测试数据缺失、manifest 引用失效、比较器配置错误）→ 不重试，直接 `FINISHED + SE`（`attempt_count=1`）；用户代码导致的 `CE` 与用户程序失败在第 1 次 attempt 正常终态，**永不重试、永不映射为 SE**。
5. 用户程序终态（AC/WA/TLE/MLE/OLE/RE/CE）与 SE 都在 `FINISHED` 上发布判定，遵循 §12.4。

状态与转换规则：

1. 只有 `state=QUEUED` 且为当前目标 run、到达 `next_attempt_at` 的 run 可被领取。
2. 领取在短事务内完成：`UPDATE ... WHERE id=? AND state='QUEUED' AND (attempt 次数上限内)`，生成 `attempt_token`、`lease_expires_at = now+60s`。
3. 心跳线程使用**独立数据库会话**，每 10 秒 `UPDATE judge_runs SET lease_expires_at=now+60, heartbeat_at=now WHERE id=? AND attempt_token=?`；失败即停止评测与发布。
4. 每个测试点写入与最终发布都在短事务中校验 `attempt_token` 匹配、`submission.current_run_id = run.id`、run 非终态。
5. 重领取新 attempt 前，在持锁事务中删除该 run 属于旧 attempt 的 `judge_case_result`。
6. `FINISHED` 为终态，不可再被领取；重复消息遇终态或存活租约 → 幂等返回。

### 12.4 发布（effective 切换）规则 [定稿]

在将 run 置为 `FINISHED` 的同一事务内：

```sql
UPDATE submissions SET effective_run_id = :run_id
WHERE id = :submission_id
  AND current_run_id = :run_id
  AND (effective_run_id IS NULL OR effective_run_id <> :run_id)
  -- 同时要求本次发布持有效 attempt_token 且 verdict <> 'SE'
```

- 初判（gen=1）非 SE 完成：`effective_run_id` 从 NULL → run。
- 重判非 SE 完成：原子覆盖为新代；重判期间旧 `effective_run_id` 始终可读。
- 重判最终 SE：**不更新** `effective_run_id`（保留旧有效结果），run 标注 SE 与 `internal_error_code`，页面显示“本次重判失败”。
- 初判 SE：`effective_run_id` 保持 NULL，计分与统计按 SE/待处理口径处理。
- 只有当前目标代的当前 attempt 能发布；旧 generation、旧 attempt_token 的发布尝试影响行数为 0 → 视为失去资格并记录诊断日志。

### 12.5 outbox 状态机

```text
创建(受理/重判/恢复追加)：(run_id, dispatch_seq=k), available_at=now, published_at=null
   │ Dispatcher 短事务：FOR UPDATE SKIP LOCKED 领取到期事件，写 claim_token + claimed_until=now+30s
   ▼
claimed ──发布 Celery 成功（消息体仅 {run_id}）──> published_at=now（条件 claim_token 匹配）
   │
   ├──发布失败 → 释放 claim，attempt_count+1，available_at=now+backoff（退避+抖动）
   └──claim 过期（claimed_until < now 且未发布）→ 可被重新领取
```

恢复扫描（每 15 秒）：

- 租约过期的 run：条件更新撤销旧 `attempt_token` → `QUEUED`，`dispatch_seq+1` 并同事务插入新 outbox 行。
- 长期 `QUEUED` 且无有效领取（`now - queued_at > 60s`）：低频重投递（追加新 outbox 行，最小间隔 60 秒），覆盖 Redis 消息丢失。
- `published_at` 标记前崩溃 → 重复消息 → Worker 以租约/终态幂等消化。

---

## 13. 测试数据包 manifest（format_version=1）[定稿]

### 13.1 包结构约束

```text
package.zip
├── manifest.json          # 必须位于 ZIP 根
└── tests/                 # 仅此目录下普通文件可被引用
    ├── 001.in
    ├── 001.out
    └── ...
```

- ZIP 内除 `manifest.json` 与被引用文件外允许存在多余文件（记 warning，不入测试集）；`tests/` 下未被引用的文件同样忽略并记 warning。
- 所有引用路径必须是 `tests/` 下的相对路径，仅 `/` 分隔。
- **跨平台可移植性（P2-R5 修订，2026-11-06）**：路径保留原始大小写用于展示与报告，但校验时按确定性规则归一化：逐段 NFC + casefold；以下情况统一拒绝——
  - 归一化后条目重复（完全同名、大小写别名、Unicode 归一化别名）→ `DUPLICATE_PATH`（422）；
  - 重复 `manifest.json`、文件与目录前缀冲突（同一路径既是文件又是目录父级）→ `DUPLICATE_PATH`（422）；
  - 段内空段/`.`/`..`、反斜杠、尾随空格或点、Windows 保留设备名（CON/PRN/AUX/NUL/COM1-9/LPT1-9，含带扩展名）→ `PATH_INVALID`（422）。
- 校验在建立文件名索引与落盘之前完成；解压后逐文件重算大小与 SHA256，与解压流摘要不一致时返回 `FILE_CONTENT_MISMATCH`（422）。

### 13.2 JSON Schema（draft 2020-12）

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://fastapi-oj.local/schemas/test-package-manifest-v1.json",
  "title": "OJ 测试数据包 manifest",
  "type": "object",
  "additionalProperties": false,
  "required": ["format_version", "cases"],
  "properties": {
    "format_version": {"const": 1},
    "name": {"type": "string", "minLength": 1, "maxLength": 100},
    "cases": {
      "type": "array",
      "minItems": 1,
      "maxItems": 500,
      "items": {"$ref": "#/$defs/case"}
    }
  },
  "$defs": {
    "case": {
      "type": "object",
      "additionalProperties": false,
      "required": ["id", "input", "answer"],
      "properties": {
        "id": {"type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$"},
        "input": {"type": "string", "pattern": "^tests/(?:[A-Za-z0-9][A-Za-z0-9_.-]*/)*[A-Za-z0-9][A-Za-z0-9_.-]*$"},
        "answer": {"type": "string", "pattern": "^tests/(?:[A-Za-z0-9][A-Za-z0-9_.-]*/)*[A-Za-z0-9][A-Za-z0-9_.-]*$"}
      }
    }
  }
}
```

Schema 是**必要非充分**条件；验证器（P2 实现）必须额外执行：

1. `cases[].id` 全局唯一（Schema 无法表达）。
2. 路径规范化后唯一（拒绝 `tests/./a.in` 与 `tests/a.in` 重复）。
3. 段不能为 `.` 或 `..`（pattern 中 `[A-Za-z0-9_.-]+` 允许纯点段，需显式拒绝）。
4. 拒绝反斜杠、盘符（`C:`、`\\`）、绝对路径、URL 编码绕过（解码后再校验一次）。
5. ZIP 条目为普通文件（拒绝符号链接、目录项冒充、设备文件）。
6. 每个 `input`/`answer` 引用的文件必须存在于 ZIP 且位于 `tests/` 下。
7. 解压时按流累计真实解压字节数与文件数（ZIP 炸弹防护），同时校验压缩率上限。
8. `case_id` → 数据库 `case_key`，`ordinal` 按 `cases` 数组顺序 1..n。

### 13.3 合法样例

**样例 1：平铺结构（A+B，两点）**

```text
demo-a-plus-b.zip
├── manifest.json
└── tests/
    ├── 001.in    "1 2\n"
    ├── 001.out   "3\n"
    ├── 002.in    "-5 7\n"
    └── 002.out   "2\n"
```

```json
{
  "format_version": 1,
  "name": "A+B demo",
  "cases": [
    {"id": "001", "input": "tests/001.in", "answer": "tests/001.out"},
    {"id": "002", "input": "tests/002.in", "answer": "tests/002.out"}
  ]
}
```

**样例 2：子目录分组（三点）**

```text
contest-set.zip
├── manifest.json
└── tests/
    ├── basic/10.in     ├── basic/10.out
    ├── edge/11.in      ├── edge/11.out
    └── big/12.in       └── big/12.out
```

```json
{
  "format_version": 1,
  "cases": [
    {"id": "10", "input": "tests/basic/10.in", "answer": "tests/basic/10.out"},
    {"id": "11", "input": "tests/edge/11.in", "answer": "tests/edge/11.out"},
    {"id": "12", "input": "tests/big/12.in", "answer": "tests/big/12.out"}
  ]
}
```

### 13.4 非法样例与错误码

| # | 输入特征 | 错误码（`details.errors[].code`） | 状态 |
| --- | --- | --- | --- |
| 1 | `format_version: 2` | `FORMAT_UNSUPPORTED` | 422 |
| 2 | 缺少 `cases` / `cases: []` | `SCHEMA_VIOLATION` / `CASE_COUNT_ZERO` | 422 |
| 3 | 两个 case 使用同一 `id` | `DUPLICATE_CASE_ID` | 422 |
| 4 | `input` 指向 ZIP 中不存在的文件 | `CASE_FILE_MISSING` | 422 |
| 5 | `answer` 文件缺失 | `CASE_ANSWER_MISSING` | 422 |
| 6 | `"input": "../etc/passwd"` | `PATH_INVALID` | 422 |
| 7 | `"input": "/abs/001.in"` 或 `"C:/x.in"`、`"C:\\x.in"` | `PATH_INVALID` | 422 |
| 8 | 路径含反斜杠 `tests\\001.in` | `PATH_INVALID` | 422 |
| 9 | ZIP 内符号链接条目 | `SYMLINK_NOT_ALLOWED` | 422 |
| 10 | `tests/a.in` 与 `tests/./a.in` 规范化后重复 | `DUPLICATE_PATH` | 422 |
| 11 | manifest 不在 ZIP 根 | `MANIFEST_NOT_FOUND` | 422 |
| 12 | 超过 500 测试点 / 2000 文件 | `TOO_MANY_CASES` / `TOO_MANY_FILES` | 422 |
| 13 | ZIP > 100 MiB、单文件 > 16 MiB、解压总量 > 512 MiB | `UPLOAD_TOO_LARGE` | 413 |
| 14 | JSON 语法错误 | `SCHEMA_VIOLATION`（`details` 附解析位置） | 422 |
| 15 | ZIP 内目录项冒充普通文件、设备文件等非普通条目（符号链接除外，见 #9） | `FILE_TYPE_INVALID` | 422 |
| 16 | 落盘文件重算摘要与解压流不一致（完整性交叉校验） | `FILE_CONTENT_MISMATCH` | 422 |

> P2 修订记录：#15 为 P2 实现期补充——§13.2 第 5 条要求拒绝"符号链接、目录项冒充、设备文件"，原表仅给出符号链接错误码，目录项/设备文件缺少定位码，故补 `FILE_TYPE_INVALID`（2026-11-06，见 IMPLEMENTATION_STATUS P2 契约修订）。
>
> P2-R5 修订记录（2026-11-06）：#16 `FILE_CONTENT_MISMATCH` 为落盘完整性交叉校验错误码（正常路径不可达，用于证明记录摘要与实际文件一致）；同时 §13.1 增补跨平台文件名可移植性规则（大小写别名/尾随点空格/设备名 → `DUPLICATE_PATH`/`PATH_INVALID`）。

---

## 14. 排行榜计算样例 [定稿]

### 14.1 练习榜

公开已发布题目：P1(1001)、P2(1002)、P3(1003)；P4 私有；P5 归档（均不计入口径）。提交事实（`context=practice`，时间为提交受理时间）：

| 提交 | 用户 | 题目 | submitted_at (UTC) | 重判前 effective | 重判后 effective |
| --- | --- | --- | --- | --- | --- |
| 101 | alice | P1 | 11-01 10:00 | AC | AC |
| 105 | alice | P1 | 11-01 11:00 | AC | **WA**（重判） |
| 109 | alice | P2 | 11-01 12:00 | AC | AC |
| 110 | bob | P2 | 11-01 12:00 | AC | AC |
| 112 | bob | P1 | 11-01 09:30 | AC | **WA**（重判） |
| 115 | carol | P3 | 11-01 13:00 | AC | AC |
| 118 | dave | P4（私有） | 11-01 14:00 | AC | AC |
| 119 | dave | P1 | 11-02 09:00 | WA | WA |
| 120 | erin | P1 | 11-02 10:00 | WA | WA |
| 121 | frank（禁用） | P1/P2/P3 | 各一条 AC | AC | AC |
| 122 | admin | P1 | 11-01 15:00 | AC | AC |

计算（每题取仍有效 AC 中最早提交时间；`last_ac_at` = 各通过题时间的最大值）：

**阶段一（重判前）**

| 排名 | 用户 | solved | 通过明细 | last_ac_at |
| --- | --- | --- | --- | --- |
| 1 | alice | 2 | P1@10:00（101、105 双 AC 去重取最早）、P2@12:00 | 12:00 |
| 1 | bob | 2 | P1@09:30、P2@12:00 | 12:00 |
| 3 | carol | 1 | P3@13:00 | 13:00 |
| 4 | dave | 0 | —（P4 私有不计，P1 为 WA） | null |
| 4 | erin | 0 | — | null |

说明：alice 与 bob 的 `solved` 与 `last_ac_at` 完全相同 → 并列 rank 1，下一名为 rank 3（竞赛排名 1、1、3）。dave、erin 同为零通过 → 并列 rank 4。frank（禁用）与 admin 不出现在榜上。

**阶段二（重判后：105→WA、112→WA）**

| 排名 | 用户 | solved | 通过明细 | last_ac_at |
| --- | --- | --- | --- | --- |
| 1 | alice | 2 | P1 仍通过（101 未受影响）、P2@12:00 | 12:00 |
| 2 | bob | 1 | P2@12:00（P1 唯一 AC 变 WA → 扣除） | 12:00 |
| 3 | carol | 1 | P3@13:00 | 13:00 |
| 4 | dave | 0 | — | null |
| 4 | erin | 0 | — | null |

覆盖验收点：反复 AC 去重保持 1；多个有效 AC 中一个变 WA 仍算通过（alice P1）；全部 AC 变 WA 后扣除（bob P1）；同分并列（1、1、3 与 4、4）；零通过排序；私有/归档/禁用/管理员过滤；清空缓存后按上述 SQL 重建结果一致。

### 14.2 比赛榜

比赛：start `2026-11-05T14:00:00.000Z`，end `2026-11-05T17:00:00.000Z`，`penalty_seconds=1200`（20 分钟），题目 A/B/C，`rule_version=acm-v1`。时间为相对开赛的分钟数（每 1 分钟 = 60 秒罚时）。排序：`solved DESC, penalty_seconds ASC, last_ac_at ASC`，并列同 `rank`（竞赛排名）。

**提交事实（重判前）**

| 用户 | 记录 | effective | 单题计分 |
| --- | --- | --- | --- |
| 甲(u1) | A: WA@+5，AC@+10 | WA，AC | A = 600 + 1×1200 = **1800 s** |
| 甲(u1) | B: CE@+20，AC@+30 | CE，AC | B = 1800 s（CE 不计罚时） |
| 甲(u1) | C: AC@+50，WA@+55 | AC，WA | C = 3000 s（首次 AC 之后的失败不加罚）→ 甲 solved **3**，罚时 1800+1800+3000 = **6600 s**，last AC **+50** |
| 乙(u2) | A: AC@+15；B: AC@+40 | AC，AC | 900 + 2400 = **3300 s**，last AC +40 |
| 丁(u4) | A: AC@+15；B: AC@+40 | AC，AC | **3300 s**，last AC +40（与乙完全同分） |
| 己(u6) | A: WA@+5，AC@+15；B: AC@+20 | WA，AC，AC | A = 900+1200 = 2100，B = 1200 → **3300 s**，last AC **+20** |
| 戊(u5) | A: AC@+10；B: AC@+20 | AC，AC | 600 + 1200 = **1800 s**，last AC +20 |
| 丙(u3) | A: SE@+8，WA@+12；B: 待判（current run QUEUED） | SE，WA，— | solved 0，wrong 1，se 1，pending 1 |
| admin | A: AC@+3（测试提交，`is_official=false`） | AC | 不计入榜单 |

罚时口径演示：CE 不罚（甲 B 只计 AC 时间）；SE 单独统计不罚（丙 A）；甲的 6600 = 三道 AC 题罚时之和（`solved` 为 3，不是 2）。

**阶段一榜（重判前，丙仍有待判 → `provisional=true`，`pending_count=1`）**

| rank | 用户 | solved | penalty | last AC | 备注 |
| --- | --- | --- | --- | --- | --- |
| 1 | 甲(u1) | 3 | 6600 | +50 | 三题全解，解题数优先于罚时 |
| 2 | 戊(u5) | 2 | 1800 | +20 | |
| 3 | 己(u6) | 2 | 3300 | +20 | 与乙/丁同罚时，last AC 更早 → 排前 |
| 4 | 乙(u2) | 2 | 3300 | +40 | 与丁完全同分（solved、罚时、last AC 全同）→ 并列 |
| 4 | 丁(u4) | 2 | 3300 | +40 | 并列 rank 4，下一名 rank 6 |
| 6 | 丙(u3) | 0 | 0 | null | pending=1，se=1 未确认 → 结算中 |

三级排序同时演示：甲靠解题数（3>2）压过低罚时的戊；己与乙/丁罚时相同、靠最后 AC 时间（+20 < +40）分序；乙与丁完全同分并列。

**重判事件**：① 甲的 A@+5 WA 重判为 AC（`submitted_at` 不变）；② 戊的 B@+20 AC 重判为 WA（其后无其他 AC）；③ 丙的 B 判完为 WA，SE 已确认（`unresolved_system_errors=0`）。

**阶段二榜（重判后，全部当前目标 run 终态 → `provisional=false`，已结算）**

| rank | 用户 | solved | penalty | last AC | 重算说明 |
| --- | --- | --- | --- | --- | --- |
| 1 | 甲(u1) | 3 | **5100** | +50 | A 最早 AC 前移到 +5 且原 WA 消失：A=300；B、C 不受影响 → 300+1800+3000 |
| 2 | 己(u6) | 2 | 3300 | +20 | 未受重判影响，凭 last AC 排在乙/丁前 |
| 3 | 乙(u2) | 2 | 3300 | +40 | |
| 3 | 丁(u4) | 2 | 3300 | +40 | 与乙完全同分 → 并列 3，下一名 rank 5 |
| 5 | 戊(u5) | 1 | **600** | +10 | B 的 AC 变 WA → 解题数与罚时重算（1800 → 600），从 rank 2 跌至 rank 5 |
| 6 | 丙(u3) | 0 | 0 | null | wrong 2（A、B 各 1 次失败计罚项；SE 不计入 wrong），se 1 已确认，pending 0 |

覆盖验收点（对照 ACCEPTANCE A6.2）：WA/TLE/MLE/OLE/RE 罚时、CE 不罚、SE 单独统计不罚、多次 AC 取首次、首次 AC 后失败不加罚、解题数 → 罚时 → 最后 AC 时间三级排序（甲/己/乙丁）、完全同分并列（乙/丁）、重判使 AC 前移（甲 6600→5100）与 AC 消失（戊 1800→600）、`(submitted_at, submission_id)` 排序确定、待判与 SE 标记、provisional/结算状态、管理员测试提交与禁用账号过滤；旧代结果迟到无法覆盖由 §12.4 条件更新保证（故障注入用例，不在算例内）。

**截止边界样例**（服务端 `clock_timestamp()` 校验，毫秒精度，左闭右开）：

| 场景 | 结果 |
| --- | --- |
| `submitted_at = 2026-11-05T14:00:00.000Z`（= start） | 受理，正常计分 |
| `submitted_at = 2026-11-05T17:00:00.000Z`（= end） | 409 `CONTEST_ENDED` |
| `submitted_at = 16:59:59.999Z` 受理，17:05 才评测完成 | 受理并计分（按受理时间） |
| 16:59:58 发起，锁等待至 17:00:03 后取库时间 | 409 `CONTEST_ENDED`（以取锁后的数据库时间为准） |
| 16:59:50 已受理，17:30 网络重试同一 `Idempotency-Key`（scope=`submit.contest`） | 202 返回原 `submission_id`，计分不受影响 |
| 未报名用户赛中提交 | 403 `CONTEST_NOT_REGISTERED` |
| 报名窗口外报名 | 409 `REGISTRATION_CLOSED` |
| 报名后赛前取消，再报名（窗口内） | 允许 |
| 管理员在比赛中提交 | 202，`is_official=false`，不计榜 |
| 已禁用账号的既有正式提交 | 保留在事实中，榜上按资格过滤 |

---

## 15. 定稿决策与确认状态

### 15.1 已定稿的关键决策

1. 幂等重放与首次受理统一返回 **202**，响应体一致（方案 §7.1 留待阶段 0 的二选一已定）。
2. 时间统一 RFC 3339 UTC **毫秒精度**（`SSS` + `Z`），窗口判定用数据库微秒精度；bigint 主键字符串化，统计/分页/排名为整数。
3. 状态码表在方案 §11 基础上引入 **413**（体积超限），401 区分 `AUTH_REQUIRED` / `SESSION_EXPIRED` / `INVALID_CREDENTIALS`；`/admin/*` 对非管理员统一 404（§1.8）。
4. 幂等唯一键为 `(user_id, scope, idempotency_key)`，scope 分 `submit.practice` / `submit.contest` / `rejudge`，`request_hash` 由 scope、路由标识与请求体全字段规范拼接（源码按原始字节哈希）。
5. manifest format_version=1 的 Schema、路径规则、非法样例与错误码（第 13 节）。
6. current/effective/attempt/generation/outbox 的发布与恢复语义（第 12 节）；每代最多 3 个 attempt（含首次，第 3 次仍失败才 SE），确定性数据错误直接 SE 不重试，SE 重判不覆盖旧有效结果。
7. 比赛题面按三阶段 + 角色的访问矩阵；赛前只暴露 `problem_count`。
8. 数据包上传采用同步校验：成功 201 + 报告，失败 422/413 + 定位错误。
9. 单次重判接口与 `RejudgeAccepted` DTO（§10.3），管理版本 DTO（AdminProblemDetail / AdminVersionSummary / AdminVersionDetail）。
10. go-judge 锁定 **v1.14.0**（2026-11-04 发布，P3 按该版本复核 API 并记录镜像 digest）。

### 15.2 可逆细节选择（不改产品规则，可随时调整）

- 会话 7 天 / 预会话 24 小时；Cookie 名 `oj_session`。
- 限流与配额默认值（提交 1 次/2s、30 次/分钟、待判 ≤5、登录/注册限额）。
- 错误码命名与 413 扩展；`FORBIDDEN` 为保留码。
- 版本创建采用显式 `POST /admin/problems/{id}/versions`（已有草稿时 409）。
- `GET /submissions` 匿名仅返回公开练习题摘要；作者/管理员见详情。
- V1 用户名不可修改，仅昵称可改；重判 `reason` 可空。
- 健康检查别名挂载根路径。
- 版本编辑字段拆分为题目级/版本级两类；`cancelled` 比赛从列表隐藏但可直读。

### 15.3 原待确认项——2026-11-06 项目所有者已采用默认规则 [已确认]

| # | 规则 | 采用的默认 | 落点 |
| --- | --- | --- | --- |
| 1 | 并发重判语义 | 当前目标 run 未到终态 → 409 `REJUDGE_IN_PROGRESS`，成功的 generation 严格单调唯一 | §10.3、§1.6 |
| 2 | 赛中未报名用户读取比赛题面 | 403 `CONTEST_NOT_REGISTERED`（不可见题面） | §7.2 矩阵 |
| 3 | 赛后题面回顾 | 登录用户可读，匿名 401 `AUTH_REQUIRED` | §7.2 矩阵 |
| 4 | 练习榜零通过用户 | 默认展示（并列排后），`include_zero=false` 可隐藏 | §8 |
| 5 | 幂等重放状态码 | 202（与首次一致） | §1.7 |

对应“待确认”标记已全部移除。

### 15.4 与基线文档及实施状态的一致性检查结果（P0 修订轮复核）

- `AI_EXECUTION_PROMPTS.md` 与交付执行者的 Prompt 一致（239 行，章节 1–12 对应）。
- 方案 §7.1 状态码二选一 → 已按 15.1-1 定稿（202）。
- 方案 §7.1 “响应含 submission_id、状态和查询地址” → `SubmissionAccepted` 字段满足（§5.1）。
- 方案 §7.3 “每代最多 3 个 attempt，包含首次；达到上限写入 SE” → §12.3 第三次 attempt 语义已逐条对齐；方案 §8.1 “受限基础设施错误最多 3 次尝试后转 SE” 一致。
- 方案 §11 管理接口集合含 `rejudge` → 已补入 P0 最小集（§10.3），原契约将重判延后至 P6 属冲突，本轮修正；批量重判仍属 P6（§11）。
- 方案 §11 状态码表未含 400/413 → 以 413 扩展并记录，未引入 400（缺幂等键用 422）；方案 “403 表示已知公开资源操作权限不足” 与本契约 §1.8 收敛一致（管理入口不用 403）。
- 方案 §4.2 比赛题面权限粒度（“按比赛时间与访问规则”）→ 细化为 §7.2 矩阵，状态码无冲突。
- ACCEPTANCE A6.2 的 9 行计分样例全部被 §14.2 覆盖（含修正后的甲 solved=3 / 6600→5100）；A0 的 manifest 合法/非法样例由 §13.3/§13.4 覆盖；A1“管理接口越权”按 §1.8 断言 404。
- 方案与清单对 CE/SE 罚时、去重通过、effective 语义的表述一致，无冲突。
- `IMPLEMENTATION_STATUS.md` 已同步：依赖版本全部标注“待锁文件解析与运行验证”，环境段改为统一走 WSL2 Docker Engine。
- 枚举、状态、错误码在本文内部自洽，并将在 P1 起同步到 OpenAPI 与前端类型（生成自真实 OpenAPI）。
