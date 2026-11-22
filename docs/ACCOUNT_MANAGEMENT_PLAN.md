# 账号管理与密码恢复实施方案

代码基线为 `db1b216`。`IMPLEMENTATION_PLAN.md` §3.2 已规划账号管理页面，后端已提供账号搜索、启用、禁用、签发和消费一次性重置凭据。此批补齐浏览器操作入口，按 [A10](ACCEPTANCE_CHECKLIST.md#a10-账号管理与密码恢复) 验收。

## 1. 范围

| 入口 | 使用者 | 操作 |
| --- | --- | --- |
| `/admin/users` | 管理员 | 按用户名搜索、分页、查看角色和状态、禁用、启用、发放一次性重置凭据 |
| `/reset-password` | 持有重置凭据的用户 | 粘贴凭据、两次输入新密码、提交并返回登录页 |
| `/login` | 登录访客 | 通过“使用重置凭据”进入重置页，未持有凭据时联系管理员 |

本批按 `API_CONTRACT.md` §3.2–3.3 接入既有 API，沿用 PostgreSQL 中的令牌消费、会话撤销和账号状态逻辑。角色作为列表展示字段。角色变更、独立撤销会话和邮件找回作为独立需求评估。

## 2. 管理入口

1. 添加懒加载路由和管理员导航入口，复用 `requiresAuth`、`requiresAdmin`。服务端继续用现有管理员权限控制。普通用户直开页面沿用现有守卫，API 仍统一 404。
2. 用现有 `apiFetch` 和生成的 `Page_User_`、`AdminUserActionResponse`、`AdminResetCredentialsResponse` 类型封装账号请求。列表按 `GET /admin/users?page&page_size&q` 查询，搜索和清空回到第一页。展示用户名、昵称、角色、状态、注册时间，以及加载、空列表和失败重试。用户 ID 从列表到写请求始终保留字符串。翻页或搜索后只允许最新请求更新列表。
3. 每行按状态展示“禁用”或“启用”。禁用前确认目标用户名，并提示该账号的所有会话都会失效。当前管理员自己的行隐藏禁用操作，避免通过页面把当前管理会话锁掉。写操作使用 `authStore.write`；同一行操作提交期间防重复，成功后更新该行或刷新当前页，失败保留当前列表并提示重试。重新启用后需要重新登录。
4. 点击“发放重置凭据”时确认目标，成功后在弹窗展示服务器返回的 `token` 与 `expires_at`。提供用户主动点击的复制按钮及手动选取方式。关闭弹窗、离页或管理员会话失效时清除凭据，丢弃迟到的响应。凭据只用于当次展示和手动转交，URL、浏览器持久化存储和日志均不写入凭据。发放并不消费凭据，旧会话在成功重置时才撤销。网络失败提示可手动再次发放，由管理员决定是否重试。

## 3. 用户重置入口

1. 登录页链接到公开路由 `/reset-password`，页面接受一次性凭据、新密码和确认密码。按现有 DTO 校验凭据 16–256 字符、新密码 8–128 字符，确认密码只在前端比较。新密码保留原始输入字符。
2. 用 `authStore.write` 获取或更新 CSRF，向 `POST /auth/reset-password/complete` 提交 `{token, new_password}`。提交期间禁用重复触发。已用、过期、无效凭据均沿用 422 错误语义，页面允许更换凭据或联系管理员。网络与服务错误用现有错误处理展示，错误提示不回显凭据和密码。
3. 成功收到 204 后清空表单，通过现有会话失效逻辑作废在途状态、清除 Pinia 用户和 CSRF，再跳转登录页。新密码可登录，旧密码及旧会话失效。若账号仍是禁用状态，登录继续由后端返回 `ACCOUNT_DISABLED`。复用改密后的会话清理逻辑，保留登录、退出和个人设置改密已有行为。
4. `/admin/users` 沿用现有 Nginx `/admin` 前缀。把 `/reset-password` 同步加入明确的 SPA 前缀列表，直开和刷新可用，保留静态未知路径 404 与 API 分流。

## 4. 定向验收

| 范围 | 验证 |
| --- | --- |
| 前端组件 | 搜索翻页、最新请求生效、写操作防重复、凭据关闭与迟到响应清理。重置表单覆盖 422 和 204 后的会话清理。 |
| 后端既有回归 | `tests/test_admin_accounts.py`、`tests/test_p1_remediation.py` 中的权限、CSRF、禁用撤销会话和重置凭据用例。按改动范围选择，使用隔离 PostgreSQL / Redis。 |
| 路由与构建 | `tests_unit/test_deploy_entrypoints.py`、`pnpm type-check`、`pnpm build` 和相关 Vitest。 |
| 同源浏览器 | 管理员搜索目标用户 → 禁用使旧会话失效 → 启用并用旧密码重新登录 → 发放凭据 → 用户在独立匿名会话重置 → 刚登录的旧会话也失效 → 用新密码登录。同次走查验证已用凭据失败、普通用户无管理入口，以及两个新增 URL 的直开与刷新。截图和报告使用脱敏证据。 |

完成后在 A10 与 `IMPLEMENTATION_STATUS.md` 记录命令、结果和未验项，保留一个可回退提交。更新 README 中的账号恢复步骤。完整 E2E、压测、故障演练与 HTTPS 验证在发版候选提交集中执行。

## 5. 完整执行 Prompt

```text
在 D:\Code\Python\fastapi-oj 基于 db1b216 完成 A10「账号管理与密码恢复」。先读 AGENTS.md、docs/IMPLEMENTATION_STATUS.md、必读基线和 docs/ACCOUNT_MANAGEMENT_PLAN.md 第 1–4 节。核对 git 状态，保留已有文档修改。使用现有 Vue 3、Element Plus、Pinia、FastAPI 账号接口及 CSRF 机制。

1. 管理员页面 /admin/users。添加导航入口和 requiresAuth / requiresAdmin 守卫。复用 GET /admin/users 的 page、page_size、q 和已有 OpenAPI 类型。用户名搜索、分页、状态、角色、时间、加载/空/失败可用，晚到的旧查询不能覆盖当前页，用户编号按字符串传递。对接 enable、disable、reset-credentials，写请求走 authStore.write。禁用确认显示目标账号和会话撤销说明，自己的行隐藏禁用入口，执行中防重复点击。

2. 发放一次性重置凭据。响应成功后仅在当前弹窗展示 token 与 expires_at，提供主动复制和手动选取。关闭、离页或管理员会话失效后清除凭据并忽略迟到响应。凭据不进入 URL、持久化存储、日志或测试截图。发放失败由管理员手动重试。提示用户到 /reset-password 粘贴凭据，成功消费后旧会话失效。

3. 登录页增加「使用重置凭据」入口，新增公开 /reset-password 页面。表单包含凭据、新密码和确认密码，按既有 DTO 校验。经 authStore.write 调用 POST /auth/reset-password/complete，处理 422、网络失败与 204。成功后清空敏感表单、旧 CSRF 和用户态，撤销在途恢复结果，再转到登录页。沿用后端的令牌、禁用和会话规则。本批使用现有接口和数据模型，避免扩大为角色变更、独立撤销会话或邮件找回。

4. /admin/users 沿用 Nginx 的 /admin 前缀，把 /reset-password 同步到有限 SPA 前缀，保留 API 与未知静态路径分流。跑相关 Vitest、pnpm type-check、pnpm build、test_deploy_entrypoints.py，以及现有账号权限、CSRF、重置定向回归。完成第 4 节的同源浏览器走查，验证禁用/启用、旧会话失效、新密码登录和令牌重放失败。

更新 README、A10 和 IMPLEMENTATION_STATUS.md。记录实跑命令、通过数、浏览器证据和未验项，交付一个可回退提交。完整 E2E、全量回归、压测、故障演练和 HTTPS 留到发版候选。回复提交号、两个页面是否走通、相关回归结果与任何待验项。
```
