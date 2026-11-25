# FastAPI OJ 实施方案

文档日期为 2026-11-06。本文是项目实现基线，配套文件为 `AI_EXECUTION_PROMPTS.md` 和 `ACCEPTANCE_CHECKLIST.md`。

P1 审阅后的补充实施要求见 `P1_REMEDIATION_PLAN.md`，对应验收为 A1R。当前 P2 审阅后修订见 `P2_REMEDIATION_PLAN.md`，对应 A2R，完成后进入 P3 真实判题闭环。

## 1. 目标与默认决策

建设一个支持日常刷题、个人排行榜、个人编程比赛和管理后台的 OJ。用户可以浏览题目、编写并提交代码、查看评测结果、参加比赛。管理员可以维护题目、测试数据、比赛和判题任务。

目前项目目录为空。本方案按从零建设设计。以下选择由方案制定者给出，项目所有者可以在实施开始前调整。

| 项目 | 初始约定 |
| --- | --- |
| 产品形态 | 中文界面，桌面优先，兼顾手机阅读 |
| 后端 | FastAPI，Python 3.12，SQLAlchemy 2，Alembic，Pydantic 2 |
| 数据库 | PostgreSQL 17，实施时核验补丁版本与依赖兼容性 |
| 任务系统 | Celery 5，Redis 7，PostgreSQL 事务发件箱 |
| 前端 | Vue 3，TypeScript，Vite，Vue Router，Pinia，Element Plus，Monaco Editor |
| 判题 | 独立 Worker 通过 REST 调用 criyle/go-judge |
| 初始语言 | C++17、Python 3，固定编译器和解释器版本 |
| 比赛 | 个人赛，ACM 计分，实时榜单 |
| 练习榜 | 按公开练习题的去重通过数排名 |
| 登录 | 同源部署，服务端会话，HttpOnly Cookie，CSRF 防护 |
| 数据存储 | PostgreSQL 存业务记录，私有文件卷存测试数据 |
| 部署 | Docker Compose，生产判题服务部署在独立 Linux 主机或虚拟机 |
| 首期规模假设 | 数百注册用户、数十人同时刷题，支持百人级比赛的压测与容量评估 |

上述容量是规划输入，实际容量由硬件、题目测试点数、单点限制和并行度决定。上线时记录真实压测结果。

### 1.1 V1 交付范围

- 注册、登录、退出、修改密码、个人资料、管理员禁用账号。
- 题目列表、搜索、标签、难度、Markdown 题面、样例、时空限制。
- 在线编辑器、语言切换、按用户与题目保存本地草稿、正式提交。
- 提交记录、编译信息、各测试点评测状态、耗时与内存。
- 公开练习排行榜、个人主页、已通过题目。
- 比赛列表、报名、比赛题面、比赛提交、实时排行榜、比赛结束后回顾。
- 管理后台的用户、题目、版本、数据包、比赛、重判与运行概况。
- 可靠任务投递、重复消费保护、故障恢复、基础日志和备份恢复。

### 1.2 后续路线

V1 验收通过后，按实际需求增加样例试运行、SPJ、交互题、OI 子任务计分、封榜、团队赛、邀请赛、题解讨论、邮件找回密码、更多语言和对象存储。

## 2. 架构与进程

```mermaid
flowchart TD
    Browser[浏览器] --> Gateway[Nginx 同源入口]
    Gateway --> Frontend[Vue 静态文件]
    Gateway --> API[FastAPI]
    API --> PG[(PostgreSQL)]
    API --> Files[私有测试数据卷]
    Dispatcher[任务投递与恢复进程] --> PG
    Dispatcher --> Redis[(Redis 消息队列)]
    Redis --> Worker[Celery 判题 Worker]
    Worker --> PG
    Worker --> Files
    Worker --> Judge[go-judge]
    API --> Cache[Redis 可重建缓存]
```

### 2.1 各部分责任

| 部分 | 责任 |
| --- | --- |
| API | 认证授权、输入校验、事务、业务查询、提交受理 |
| Dispatcher | 扫描发件箱、投递消息、恢复超时与丢失任务 |
| Worker | 编译、逐点运行、比较答案、落库、发布有效结果 |
| go-judge | 执行命令，提供资源限制与隔离环境 |
| PostgreSQL | 提交、评测历史、比赛配置与榜单的持久化依据 |
| Redis | 消息传递、短期缓存、限流 |
| Nginx | TLS 入口、静态文件、API 反向代理、请求大小限制 |

API 与 Worker 共享领域模型和判题协议代码，分别启动进程。API 使用异步数据库会话与异步 HTTP 能力。Celery Worker 使用独立同步数据库会话和同步 HTTP 客户端。每个请求、任务、心跳线程分别建立会话，连接池按进程初始化。SQLAlchemy 的会话对象需要遵循各自的并发使用约束。[SQLAlchemy 官方文档](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)

重型任务交由独立任务进程执行，API 在受理提交后返回提交编号。FastAPI 官方对跨进程、较重后台任务给出了任务队列的使用建议。[FastAPI 官方文档](https://fastapi.tiangolo.com/tutorial/background-tasks/#caveat)

### 2.2 仓库组织

```text
fastapi-oj/
  backend/
    app/
      api/                 HTTP 路由与依赖
      core/                配置、会话、日志
      models/              SQLAlchemy 模型
      schemas/             请求与响应模型
      services/            用户、题目、提交、比赛、排名
      judge/               语言配置、go-judge 客户端、比较器
      tasks/               Celery 任务、发件箱、故障恢复
      storage/             私有文件读写
    migrations/
    tests/
    pyproject.toml
    uv.lock
  frontend/
    src/
      api/
      components/
      views/
      stores/
      router/
    package.json
    pnpm-lock.yaml
  deploy/
    compose.yaml
    compose.judge.yaml
    nginx/
    judge/
  docs/
    IMPLEMENTATION_PLAN.md
    AI_EXECUTION_PROMPTS.md
    ACCEPTANCE_CHECKLIST.md
```

目录随已实现模块建立。Router 处理 HTTP，Service 处理业务事务，judge 模块处理评测协议。优先直接使用 SQLAlchemy，新增抽象应有具体复用场景。

### 2.3 版本管理

实施阶段核验依赖当前稳定版本和 Python 3.12 兼容性，选择确定版本并提交锁文件。Compose 镜像固定版本，上线使用 digest。go-judge、编译器、Python 解释器与 mount/seccomp 配置组成独立的评测环境版本。

开发阶段提供应用 Compose 与 Linux 判题 Compose。Windows 主机可运行编辑器与前端开发工具，Celery 和 go-judge 的集成验收在 Linux 或 WSL2 Linux 环境完成。

## 3. 页面与用户流程

### 3.1 公共页面

| 路由 | 内容 |
| --- | --- |
| `/` | 站点介绍、近期比赛、进入题库 |
| `/problems` | 分页题库，编号/标题搜索，标签与难度筛选，个人状态 |
| `/problems/:slug` | 题面、样例、限制、编辑器、提交入口；受理后原地显示本次评测结果与详情链接 |
| `/submissions` | 有权限查看的提交摘要与筛选 |
| `/submissions/:id` | 状态、资源消耗，拥有权限时展示源码和编译信息 |
| `/rankings` | 公开练习排行榜 |
| `/users/:username` | 昵称、公开练习统计、已通过公开题目 |
| `/contests` | 即将开始、进行中、已结束的已发布比赛 |
| `/contests/:id` | 比赛介绍、报名状态、时间和规则 |
| `/contests/:id/problems/:label` | 比赛专属题面和编辑器；受理后按比赛上下文原地显示结果 |
| `/contests/:id/submissions` | 自己的比赛提交，管理员可查看全量 |
| `/contests/:id/standings` | 比赛排行榜 |
| `/login`、`/register`、`/settings` | 认证与个人设置 |

所有列表包含加载、空数据、请求失败、分页状态。服务器时间用于比赛倒计时校准。服务器重新校验提交时间和权限。

### 3.2 管理页面

- 概览展示队列积压、评测中的任务、近期 SE、判题节点健康信息。
- 用户页提供搜索、角色变更、禁用、密码重置和会话撤销。
- 题目页提供草稿编辑、样例、标签、数据包验证、发布与归档。直接打开已有草稿，已发布且无草稿时通过「编辑题目」继续修改。
- 比赛页提供时间、报名开关、题目顺序、语言白名单、发布与取消。
- 提交页提供状态筛选、故障原因、单次重判和受限批量重判。
- 重要变更记录操作者、对象、时间、原因与必要的变更摘要。

### 3.3 编辑器体验

- 默认 C++17，记住用户上次选择的语言。
- 草稿键包含用户、题目、语言及比赛上下文，提供清理入口。
- 提交按钮展示受理状态，网络重试复用同一幂等键。
- 提交受理后留在题目页，在共用结果区显示编号、状态、资源、通过点数与「查看详情」；草稿、语言和编辑位置保留。
- 桌面题面与编辑器并排，窄屏用「题面／作答／结果」切换；提交受理后可查看结果并回到原编辑器继续作答。
- 结果按 2 秒轮询，持续等待时退避到 5 秒；终态、隐藏或离开页面停止。重判时把「上次有效结果」与本次进度分开。
- 同一次操作的网络重试与 CSRF 刷新复用原幂等键；收到 202 后再次主动提交使用新键。切题、切赛、切账号或卸载后，旧请求与迟到响应不得更新当前结果。
- 进入终态后停止轮询，页面卸载或隐藏时清理定时器或降低频率。
- 重判期间展示当前评测进度与上一份有效结果的时间。
- 状态同时使用文字和颜色表达，表格与编辑器支持键盘操作。

## 4. 角色、可见性和认证

### 4.1 角色

V1 使用 `user` 和 `admin` 两种角色。管理员创建和维护题目、比赛。比赛管理员提交标记为测试提交，榜单仅统计普通参赛用户的正式提交。

### 4.2 数据可见性

| 数据 | 游客 | 登录用户 | 管理员 |
| --- | --- | --- | --- |
| 公开题面、公开练习榜 | 可读 | 可读 | 可管理 |
| 练习提交摘要 | 仅公开题目的普通摘要 | 同左，另含自己的可见记录 | 可读 |
| 源码、编译日志 | 按提交作者权限 | 仅本人提交 | 可读 |
| 隐藏测试输入、标准输出、存储路径 | 按管理权限 | 按管理权限 | 可管理 |
| 已发布比赛介绍 | 可读 | 可读 | 可管理 |
| 比赛题面 | 按比赛时间与访问规则 | 开始后参赛者可读，结束后登录用户可回顾 | 可读 |
| 比赛提交 | 按管理权限 | 仅本人提交 | 可读 |
| 比赛排行榜 | 已发布且开始后可读 | 同左 | 可读 |

这里“摘要”只含提交编号、用户、题目、语言、状态、耗时、内存与提交时间。源码、编译输出、隐藏测试内容与内部错误细节分别使用权限明确的响应模型。无权限读取私有资源时统一返回 404。

题目具有 `private`、`public` 可见性及 `draft`、`published`、`archived` 生命周期。私有题目可通过比赛上下文授权访问。普通题库和练习提交接口依据公开状态过滤。比赛专属提交始终通过比赛路由查询，公开提交列表只统计练习上下文。

比赛开始前，选手可见比赛介绍与题目数量。开始后返回题目编号、名称、题面与限制。比赛结束后，登录用户可在比赛上下文回顾题目。题目加入公开题库需要管理员单独发布。发布操作检查正在进行或即将开始的关联比赛，并显示可能影响比赛题目保密性的阻塞原因。

### 4.3 会话与账号

- 用户名按小写规范化后唯一，保留原始展示名或昵称。
- 密码使用成熟 Argon2id 库生成带参数和盐的哈希，参数按服务器负载验证。
- 登录成功生成高熵随机会话令牌，数据库保存其摘要，Cookie 保存原令牌。
- 生产 Cookie 使用 `Secure`、`HttpOnly`、`SameSite=Lax` 和明确的有效期。
- 服务端会话有效期默认 7 天。退出删除当前会话，改密码和账号禁用撤销全部会话。
- 登录、注册和管理重置接口均执行速率限制，日志去除密码和 Cookie。
- 管理员通过交互命令初始化，密码来自安全输入或部署秘密。
- 管理重置发放一次性、短时有效凭据，首次使用要求设置新密码，界面提示撤销旧会话。

Argon2id 和密码哈希参数应遵循成熟实现与部署条件进行选择。[OWASP 密码存储指南](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)

写操作核验允许的 Origin，并使用与服务端会话绑定的 CSRF 令牌。匿名登录和注册也使用预会话与 CSRF 校验。前端先读取 `/auth/csrf`，再通过 `X-CSRF-Token` 发送令牌。会话中保存可重复读取的随机 csrf_token，同一会话内 GET 保持稳定，支持多标签页。登录后轮换会话并重新获取令牌，multipart 上传同样校验。[OWASP CSRF 指南](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)

## 5. 题目、版本和测试数据

### 5.1 题目字段

题目包含编号、slug、标题、难度、标签、题面、输入说明、输出说明、样例、提示、可见性和生命周期。限制以每个测试点为单位，包括 CPU 时间、墙钟时间、内存、输出大小。

题目版本存储题面快照、样例、测试集、比较器、资源限制、语言允许列表和变更说明。发布后的版本保持不可变。编辑已发布题目时后台创建一份草稿，题目页只展示当前草稿或正在使用的发布内容。发布更新后，题目记录指向新的发布快照。

练习提交在受理时绑定当前发布版本。比赛题目绑定指定版本。历史提交继续使用受理时绑定的版本。归档后的题目保留历史引用，管理员可查询和重判。

### 5.2 数据包协议

V1 上传 ZIP，包内结构如下。

```text
manifest.json
tests/
  001.in
  001.out
  002.in
  002.out
```

manifest 字段在阶段 0 定稿，至少包含 `format_version=1`、有序 `cases`。每个测试点含 `id`、`input`、`answer`。`id` 使用受限 ASCII 字符并唯一。路径只能引用 `tests/` 下的普通文件。样例单独通过题面管理接口维护。

最小内容示例为下列结构。

```json
{
  "format_version": 1,
  "cases": [
    {"id": "001", "input": "tests/001.in", "answer": "tests/001.out"},
    {"id": "002", "input": "tests/002.in", "answer": "tests/002.out"}
  ]
}
```

测试点顺序由 cases 数组决定，数据包中的文件名可按此示例组织。验证时至少需要一个测试点。

建议初始上传上限为 ZIP 100 MiB、解压总量 512 MiB、500 个测试点、2,000 个文件、单文件 16 MiB，均可配置。验证器按流读取并累加真实解压大小，核对文件摘要、路径和引用完整性，记录测试集内容摘要。

处理流程如下。

1. 将上传流写入独立临时目录，限制输入大小。
2. 校验 ZIP 文件数量、压缩率、文件类型和实际解压大小。
3. 规范化路径，拒绝绝对路径、盘符、父目录跳转、符号链接、特殊文件和重复规范化名称。
4. 校验 manifest 和每个输入/输出文件，报告具体错误。
5. 写入不可变内容目录，完成原子发布。
6. 在数据库事务中建立测试集与题目版本引用。
7. 定时清理无数据库引用、超过宽限期的临时文件与孤立内容目录。

应用和 Worker 通过受控存储键读取数据。Worker 对测试数据卷使用只读挂载。Nginx 的静态目录与私有测试数据卷分别配置。

### 5.3 比较规则

V1 提供 `tokens` 和 `exact` 两种比较器，默认 `tokens`。

- `tokens` 按 ASCII 空白字节集合分割内容，逐个比较非空 token。`1 2\n` 与 `1\t2` 相等，`1` 与 `1.0` 不相等。Unicode 空格按普通字节处理。
- `exact` 逐字节比较，换行、末尾空白和末尾换行均参与比较。

比较器读取受大小限制的字节内容，使用可验证的字节读取路径。go-judge 的输出收集与文件下载行为需要通过真实环境测试，包含非 UTF-8 输出用例。实现时可使用缓存文件加二进制下载保留 stdout 原始字节。

V1 每次提交编译一次，按 manifest 顺序运行测试点，首次出现用户程序失败时终止后续测试。后续点记录为 `SKIPPED`。隐藏输入、标准答案和用户程序在隐藏测试上的输出保留于受控内部诊断范围，用户查看状态和资源统计。

## 6. 数据模型

所有业务时间存储为 UTC `timestamptz`，前端默认以 Asia/Shanghai 展示。内部主键可使用 bigint，前端将 bigint 编号当作字符串处理。外键、唯一约束、检查约束和索引通过 Alembic 管理。

### 6.1 核心表

| 表 | 主要字段与约束 |
| --- | --- |
| `users` | id，username_normalized 唯一，nickname，password_hash，role，status，created_at |
| `sessions` | token_hash 唯一，user_id 可空用于预会话，csrf_token，expires_at，created_at |
| `password_reset_tokens` | token_hash 唯一，user_id，expires_at，used_at，created_by，created_at |
| `tags` | id，name 唯一 |
| `problem_tags` | problem_id、tag_id 联合唯一 |
| `problems` | id，slug 唯一，title，difficulty，visibility，status，published_version_id，created_by |
| `problem_versions` | id，problem_id，version_no，题面/样例快照，test_suite_id，checker，limits，change_note，published_at |
| `test_suites` | id，content_hash，storage_key，manifest，case_count，total_bytes，created_at |
| `test_cases` | id，test_suite_id，case_key，ordinal，input_key，answer_key，size，hash |
| `language_profiles` | id，language_key，profile_version，环境镜像 digest，compile/run argv，资源策略，enabled |
| `submissions` | id，user_id，problem_id，problem_version_id，language_profile_id，source，context，contest_id，contest_problem_id，is_official，submitted_at，idempotency_key，request_hash，current_run_id，effective_run_id |
| `judge_runs` | id，submission_id，generation，problem_version_id，language_profile_id，state，verdict，attempt_count，attempt_token，lease_expires_at，heartbeat_at，next_attempt_at，started_at，finished_at，max_cpu_ms，max_memory_bytes，total_cpu_ms，compile_log，internal_error_code，system_error_acknowledged_at/by/reason |
| `judge_case_results` | run_id，attempt_token，test_case_id，ordinal，verdict，cpu_ms，wall_ms，memory_bytes，exit_code，signal，有效结果按 run 与测试点唯一 |
| `outbox_events` | id，run_id，dispatch_seq，available_at，claimed_until，claim_token，published_at，attempt_count，last_error |
| `contests` | id，title，description，status，start_at，end_at，registration_open_at，registration_close_at，penalty_seconds，allowed_languages，created_by |
| `contest_problems` | id，contest_id，problem_id，problem_version_id，label，ordinal，title_snapshot |
| `contest_registrations` | contest_id、user_id 联合唯一，registered_at，status |
| `audit_logs` | actor_id，action，object_type，object_id，reason，request_id，summary，created_at |

题目版本的 limits 和语言配置可用经过 schema 校验的 JSONB。核心关联和查询条件保持独立列。评测运行记录保存实际使用的语言配置与限制快照，便于追溯。

### 6.2 约束与索引

- `problem_versions(problem_id, version_no)` 唯一。
- `test_cases(test_suite_id, case_key)` 和 `(test_suite_id, ordinal)` 唯一。
- `contest_problems(contest_id, label)`、`(contest_id, ordinal)`、`(contest_id, problem_id)` 唯一。
- `submissions(user_id, idempotency_key)` 唯一，相同键的请求内容需要匹配 request_hash。
- `judge_runs(submission_id, generation)` 唯一。
- `outbox_events(run_id, dispatch_seq)` 唯一，待投递记录建立部分索引。
- `judge_runs(state, lease_expires_at)`、`submissions(user_id, submitted_at, id)`、`submissions(problem_id, submitted_at, id)` 建立索引。
- 比赛排行查询使用 `(contest_id, user_id, contest_problem_id, submitted_at, id)`，配合有效结果关联。
- `context=practice` 时比赛字段为空，`context=contest` 时比赛字段完整。
- 比赛结束时间大于开始时间，报名起止有序且报名截止时间不晚于比赛结束。
- 验证 `contest_problem_id`、`contest_id`、problem/version 的一致关系，可使用复合外键与事务内校验。
- 验证 current/effective run 归属于同一 submission，避免跨提交引用。
- 被提交或比赛引用的版本、语言环境和测试集保留，文件垃圾回收核对引用。

### 6.3 两个评测指针

`current_run_id` 指向当前目标评测。`effective_run_id` 指向最近一次已正式发布的有效评测结果。

初次评测完成前 effective 为空。重判时保留旧有效结果，页面展示重判进度。新目标评测产生用户程序终态时原子更新 effective。目标评测最终为 SE 时保留旧有效结果并标注本次重判失败。只有当前目标 run 的当前 attempt 可以发布结果。

榜单和通过统计使用 effective 结果。评测历史展示每一代运行记录。管理员可查看旧代结果，普通用户只查看自己的评测历史。

V1 重判固定使用原提交的题目版本与语言 profile。需要新数据规则的题目产生新版本，练习新提交使用新版本。因评测环境损坏而恢复服务时重建相同环境版本。新版本历史迁移评测的管理流程可在后续增加，届时显式记录目标版本与成绩影响。

## 7. 提交、队列与恢复

### 7.1 受理提交

客户端提供 `Idempotency-Key`，单次点击与网络重试保持一致。服务端执行以下短事务。

1. 校验身份、CSRF、请求大小和结构，按用户与幂等键查找既有提交，验证 request_hash 与访问权限后可返回原受理结果。
2. 对同一用户的提交入口做短期序列化或等价原子限制，取得保护后再次查询幂等键，再校验题目访问、语言、比赛资格、速率和排队配额。
3. 在比赛场景取得比赛配置所需锁，随后读取数据库实际当前时间，写入 submitted_at 并检查 `start_at <= submitted_at < end_at`。
4. 写入不可变源码和上下文，绑定题目版本与语言配置。
5. 创建 generation=1 的 judge_run 和对应 outbox_event，设置 current_run_id。
6. 提交事务后返回 202，响应含 submission_id、状态和查询地址。

同一幂等键且请求相同返回原提交。内容不同返回 409。返回的状态码可保持 202 或在幂等重放时使用 200，阶段 0 固定一种并加入测试。

request_hash 包含规范化上下文、题目、语言和原始源码字节。已成功受理的同内容请求，在比赛截止后重放仍可返回原结果，读取权限继续按当前身份检查。

受理时间使用 PostgreSQL `clock_timestamp()` 或等价的数据库实际时钟值，取值发生在等待锁之后。PostgreSQL 的事务开始时间函数具有不同语义，需要通过跨越截止时间的锁等待测试验证该入口。[PostgreSQL 时间函数](https://www.postgresql.org/docs/current/functions-datetime.html#FUNCTIONS-DATETIME-CURRENT)

### 7.2 发件箱投递

Dispatcher 使用短事务和 `FOR UPDATE SKIP LOCKED` 领取到期事件，写入有期限的 claim_token 后提交，再向 Celery 发布仅包含 run_id 的消息。成功后依据 claim_token 更新 published_at，失败则退避重试。领取过期可以重新投递。

这种行锁方式适用于队列式消费，具体语义参考 PostgreSQL 官方说明。[PostgreSQL SELECT 文档](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE)

在发布后、标记成功前崩溃会产生重复消息，因此 Worker 需要幂等领取。评测状态以 PostgreSQL 为依据。任务消息保持精简，Worker 重新读取受信配置。

### 7.3 Worker 领取与租约

- 仅领取当前目标、已到执行时间、处于 QUEUED 的 run。
- 用条件更新或行锁生成随机 attempt_token，递增 attempt_count，设置 60 秒租约。
- 领取后提交事务，再进行网络和沙箱操作。
- 独立心跳每 10 秒续租，使用 run_id 和 attempt_token 做条件更新。
- 心跳线程使用独立数据库会话。续租失败、令牌失效或 run 已被替代时，停止后续测试点并放弃结果发布。
- 每条测试点写入和最后发布均在同一短事务内锁定关联行并检查 attempt_token 和 current_run_id，或使用提供等价原子保障的条件写入。
- 重复消息遇到存活租约或终态时完成幂等返回。

需要同时锁定 submission 与 run 的操作统一按 submission、run 顺序取得锁。重新领取时在持锁事务中清理该 run 的旧 attempt 测试点。旧 token 的条件写入失败后立即退出，避免重试结果与旧进程结果混合。

Celery 使用晚确认、低预取和受控并发，按所选版本核验 `acks_late`、`task_reject_on_worker_lost`、`worker_prefetch_multiplier` 的行为。任务需适应重新投递。[Celery 任务文档](https://docs.celeryq.dev/en/stable/userguide/tasks.html)

### 7.4 恢复与重试

Dispatcher 每 15 秒执行恢复扫描。

- 对过期的运行租约使用条件更新撤销旧 token，将任务重新置为 QUEUED，增加 dispatch_seq 并同事务追加发件箱事件。
- 对长期 QUEUED、没有有效领取的任务做低频重新投递，建议间隔 60 秒，避免 Redis 丢失消息后持续积压。
- 每代评测最多执行 3 个 attempt，包含首次执行。采用有上限的退避和抖动，next_attempt_at 防止提前领取。达到上限写入 SE，保留可诊断错误码。
- 编译错误和用户程序终态直接结束。连接超时、沙箱重启、临时缓存失效等基础设施问题触发自动恢复。
- 若编译缓存随 go-judge 重启失效，新的 attempt 从编译开始，旧 attempt 的测试点结果清理或隔离。
- 管理员重判创建新 generation，单次请求使用幂等键与审计日志，旧代任务失去发布资格。

Redis visibility timeout 应高于任务总预算并留出回收余量。实际恢复同时依赖数据库扫描与执行令牌校验，配置值及重投递行为需要真实验证。[Celery Redis 文档](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html)

### 7.5 运行预算

限制包括每点 CPU、每点墙钟、内存、输出、进程数，以及单次提交的测试点数和总评测预算。建议默认总预算 180 秒，管理端发布前校验题目的最坏运行预算，超出时要求调整限制或受控提高预算。

预算校验按编译墙钟上限、全部测试点墙钟上限之和及请求开销余量计算，使用语言 profile 中实际生效的限制。总预算以每个 attempt 为单位计时，排队耗时单独统计。

沙箱 clockLimit、HTTP 超时、单任务总预算、Celery 软硬时限按从内到外递增设置。HTTP 超时包含排队和传输余量。硬时限属于进程恢复保护。整体超预算归为 SE 并给出管理员诊断，题目发布校验避免有效题目因预算配置被反复重试。

Worker 并发与 go-judge parallelism 按实际内存和 CPU 配置。首个部署从单 Worker 进程、少量执行槽开始，以压测结果调整。

## 8. 判题实现约定

### 8.1 状态

内部运行状态为 QUEUED、COMPILING、RUNNING、FINISHED。展示终态由 verdict 决定。

| Verdict | 含义 |
| --- | --- |
| AC | 所有测试点通过 |
| WA | 程序正常退出且输出比较失败 |
| CE | 用户源码编译失败，或触及编译资源限制 |
| TLE | 运行 CPU 或墙钟超限 |
| MLE | 运行内存超限 |
| OLE | 运行输出超限 |
| RE | 用户程序非零退出、信号终止或危险系统调用 |
| SE | 评测基础设施、环境或数据配置错误 |
| SKIPPED | 前序测试点失败后跳过的测试点 |

go-judge 的 `Accepted` 表示执行成功，Worker 随后比较答案。`File Error`、`Internal Error`、缺失编译产物等需要结合阶段区分配置和执行问题。未知状态归为 SE 并记录原始内部诊断。[go-judge API](https://docs.goj.ac/api)

### 8.2 编译和运行

1. 读取不可变的题目、语言环境和限制快照。
2. C++ 使用固定 argv 编译，建议初始选项为 `g++ main.cpp -std=c++17 -O2 -pipe -o main`。
3. 编译成功后保存沙箱返回的产物 fileId，同一 attempt 的测试点复用该产物。
4. Python 使用固定解释器执行受控文件，语言环境中定义语法检查方式及错误映射。
5. 每个测试点在新的执行环境运行，只传入该点输入、用户程序和所需运行库。
6. 收集 stdout、受限 stderr 和资源统计，按比较规则产生结果。
7. 首个失败点结束评测，汇总最大单点 CPU 时间、最大内存和总 CPU 时间。
8. 在 finally 中清理缓存产物和下载的临时文件，异常清理失败由 TTL 兜底。

编译和运行都在 go-judge 受限环境执行。源文件名、可执行文件名和命令由服务端定义，用户只提供语言标识与源码。采用 argv 数组传参。

go-judge 支持编译产物缓存、后续执行复用和显式删除缓存。缓存 fileId 只在所属 go-judge 节点有效，attempt 内固定路由到同一个节点。[go-judge 官方示例](https://docs.goj.ac/example)

### 8.3 限制初始值

| 项目 | 建议起点 |
| --- | --- |
| 源码 | 64 KiB，按 UTF-8 字节计 |
| 默认运行 CPU | 1,000 ms / 测试点 |
| 默认运行墙钟 | 3,000 ms / 测试点 |
| 默认运行内存 | 256 MiB |
| stdout | 4 MiB / 测试点 |
| stderr | 256 KiB / 测试点 |
| 编译 CPU / 墙钟 | 10 秒 / 20 秒 |
| 编译内存 | 512 MiB |
| 编译诊断存储 | 最多 256 KiB，截断时标记 |
| 用户待处理提交 | 每人最多 5 个，按当前目标 run 计数 |
| 提交频率 | 每用户每 2 秒 1 次，另设 IP 与账号维度限流 |

各语言 profile 明确运行进程限制、栈限制和可能的时空倍率，题面显示实际生效值。C++ 与 Python 初始均使用 1.0 倍率，运行环境验收后再按站点规则调整。编译需要较多子进程，单独配置 procLimit。

时间发送给 go-judge 时统一换算为纳秒，内存使用字节。CPU 和墙钟分别保存，展示精度与榜单无关。返回格式与限制字段需要针对锁定版本完成协议测试。[go-judge API](https://docs.goj.ac/api)

### 8.4 Linux 判题环境

基于固定 Linux 镜像构建含 g++、Python 及运行库的评测环境，启动时核验版本。为编译和运行分别验证文件挂载、网络访问、进程及文件大小限制。

生产判题服务使用独立 Linux 主机或虚拟机，接口仅对 Worker 网络开放并配置鉴权。go-judge 的 Docker 部署使用较高权限以支持嵌套隔离，应结合实际版本核验 mount、seccomp、cgroup 和 `-no-fallback`。网络命名空间采用隔离配置，并用真实程序验证外网、宿主机和应用内网访问行为。[go-judge API 部署说明](https://docs.goj.ac/api)

沙箱只读挂载编译器和运行库，工作目录使用限额临时文件系统。应用配置、数据库凭据、整套测试答案和宿主机管理接口分别保持在沙箱可访问范围之外。参考官方 rootfs 配置并逐项核验挂载结果。[go-judge RootFS 文档](https://docs.goj.ac/rootfs)

## 9. 练习排行榜

### 9.1 统计定义

- 只统计 `context=practice`、当前公开且 published 的题目。
- 每个用户每道题最多计一次通过，依据 effective run 的 AC 判定。
- 同一道题多次 AC 时，通过时间取当前仍有效的最早 AC 提交的 submitted_at。
- 排名依次按通过题数降序、最后一道有效通过题的通过时间升序排列。
- 两个主排序字段完全相同的用户并列，使用竞赛排名 `1、1、3`。user_id 仅用于并列行稳定排序。
- 零通过用户放在其后并列，可通过筛选隐藏。
- 禁用账号、管理员账号按明确的 eligibility 条件从公开榜中过滤。
- 题目归档、可见性变更、账号禁用和重判都能触发重算。

练习提交总数、AC 提交数和通过题数分别计算。比赛成绩通过比赛榜展示。题库通过率以公开练习的已完成、有效用户程序评测为分母，CE 计入，SE 与待评测记录单独统计。

公开站点统计采用相同的普通、启用账号资格过滤。个人页明确区分自己的全部提交记录与公开榜统计范围。账号改名保持 user_id 和历史成绩关系。

### 9.2 实现

先实现基于提交事实和 effective 结果的正确 SQL 查询，添加必要索引。规模增长后缓存 5 到 15 秒，并提供生成时间。提供显式重建入口，清理缓存后可从 PostgreSQL 重建一致结果。

## 10. 比赛规则

### 10.1 生命周期

比赛管理状态为 draft、published、cancelled。published 比赛按数据库时间派生 upcoming、running、ended，页面与 API 使用同一规则。

创建时设置标题、介绍、开始结束时间、报名时间窗、语言白名单、题目顺序和每次错误罚时。默认错误罚时为 20 分钟，持久化为 1,200 秒。

发布前校验所有题目已存在可用版本、测试集完整、语言环境可用、时间合法。开始后锁定计分规则、比赛时间和题目版本。管理员仍可创建同版本重判，并保留审计记录。

报名在 `registration_open_at <= now < registration_close_at` 生效。默认允许比赛进行中报名，报名截止时间默认等于比赛结束时间。结束后允许登录用户回顾题面，正式提交仅在比赛时间窗内受理。

### 10.2 正式提交资格

正式提交需要普通账号、有效报名、比赛处于运行时间、题目属于比赛、语言满足题目与比赛白名单。管理员测试提交标记 `is_official=false`。

is_official 在受理时写入并保留。比赛榜还根据当前账号是否启用过滤参赛者，管理界面可查看被过滤的成绩与原因。

submitted_at 使用服务端事务内受理时间，截止边界采用左闭右开。截止前受理、截止后评测完成的提交参与排名。客户端倒计时与网络发送时间仅作展示。

### 10.3 ACM 计分

对每位用户的每道比赛题目，将正式提交按 `(submitted_at, submission_id)` 排序，使用当前 effective 结果。

1. 查找最早 AC。
2. 已通过时，该题计 1 道通过题。
3. 罚时为该 AC 距比赛开始的整秒数，加上此前 WA、TLE、MLE、OLE、RE 的次数乘 1,200 秒。
4. CE 和 SE 计入对应状态计数，罚时计数只包含上一项列出的状态。
5. 尚未通过时，该题罚时贡献为 0，榜单显示已判错次数与待判数量。
6. 首次 AC 后的提交保留记录，排名依据最早有效 AC 计算。

总排序依次为解题数降序、总罚时升序、最后一次计分 AC 的受理时间升序。三个字段相同则并列，使用竞赛排名。稳定展示按 user_id 排序。

示例中两名用户均通过 2 题。

| 用户 | A 题 | B 题 | 总罚时 |
| --- | --- | --- | --- |
| 甲 | 第 10 分钟 AC，此前 1 次 WA | 第 30 分钟 AC | 60 分钟 |
| 乙 | 第 15 分钟 AC | 第 40 分钟 AC | 55 分钟 |

乙排在甲前。若甲此前的记录为 CE，则其总罚时为 40 分钟。

### 10.4 未判、重判和最终榜

榜单显示未判数量与 `provisional` 标记。比赛结束后仍有待判任务时显示“结算中”。所有当前目标评测完成且无未解决 SE 后显示已结算。SE 由管理员重判或审计标记为已处理，榜单保留相关说明。

SE 确认保存操作者、时间和原因，表示该基础设施异常已人工处理，原始 verdict 保留。pending 与 SE 统计读取 current run，计分读取 effective run。比赛取消后历史记录仍可审计，客户端停止新的报名与正式提交。

重判期间继续使用旧 effective 结果，公开显示榜单正在更新。新结果发布后从提交事实重算，尤其处理早期 WA 变 AC、AC 变 WA、首次 AC 前移或后移。比赛结束后重判同样触发新的榜单版本和更新时间。

V1 首先使用可重建查询和短期缓存，排行榜响应包含 `generated_at`、`provisional`、`pending_count`、`unresolved_system_errors` 和采用的规则版本。所有排行榜数据来自一致数据库快照。

## 11. HTTP 接口基线

统一前缀 `/api/v1`。成功响应使用有类型的资源对象，分页使用 `items`、`page`、`page_size`、`total`。page_size 默认 20，上限 100。输入、响应和 OpenAPI 同步维护。

错误响应统一含 `code`、`message`、`details`、`request_id`。details 仅承载可公开信息。401 表示登录失效，403 表示已知公开资源操作权限不足，404 用于资源不存在或私有资源访问，409 用于冲突，422 用于校验失败，429 用于限流，503 用于暂时不可用。

| 方法 | 路由 | 功能 |
| --- | --- | --- |
| GET | `/auth/csrf` | 获取预会话或当前会话 CSRF 令牌 |
| POST | `/auth/register` | 注册 |
| POST | `/auth/login` | 登录与会话轮换 |
| POST | `/auth/logout` | 退出 |
| GET | `/auth/me` | 当前账号 |
| POST | `/auth/change-password` | 修改密码 |
| POST | `/auth/reset-password/complete` | 一次性凭据设置新密码 |
| GET/PATCH | `/users/me` | 当前个人资料 |
| GET | `/users/{username}` | 公开资料 |
| GET | `/tags` | 题目标签 |
| GET | `/problems` | 公开题目列表 |
| GET | `/problems/{slug}` | 公开题目与版本摘要 |
| GET | `/languages` | 可用语言与实际环境版本 |
| POST | `/submissions` | 受理练习提交 |
| GET | `/submissions` | 有权限的练习提交列表 |
| GET | `/submissions/{id}` | 有权限的提交详情与当前评测 |
| GET | `/submissions/{id}/source` | 本人或管理员读取源码 |
| GET | `/submissions/{id}/runs` | 本人或管理员读取评测历史 |
| GET | `/rankings/practice` | 练习排行榜 |
| GET | `/contests` | 比赛列表 |
| GET | `/contests/{id}` | 比赛信息与服务端时间 |
| POST/DELETE | `/contests/{id}/registration` | 报名和赛前取消报名 |
| GET | `/contests/{id}/problems` | 按时间与权限获取比赛题目 |
| GET | `/contests/{id}/problems/{label}` | 比赛题面 |
| POST | `/contests/{id}/submissions` | 比赛提交 |
| GET | `/contests/{id}/submissions` | 自己的比赛提交 |
| GET | `/contests/{id}/standings` | 比赛排行榜 |
| GET | `/health/live` | 进程存活 |
| GET | `/health/ready` | 应用依赖就绪，内部细节受访问控制 |

管理接口置于 `/admin`，包括 users、problems、versions、test-suites、contests、submissions、rejudge、judge-health、audit-logs。受理后的数据包使用 opaque id，读取接口逐次校验权限。批量重判通过后台作业分页处理，限定批量规模和提交速率。

SE 人工确认使用 `/admin/judge-runs/{id}/acknowledge-system-error` 并要求原因。通用提交详情接口根据提交上下文重新执行授权，比赛提交列表保持在比赛路由内。

阶段 0 需要固化关键 DTO。至少包括题目详情、提交受理、提交摘要、私有提交详情、比赛详情、比赛榜单、管理版本和错误对象。代码生成的前端类型需要基于真实 OpenAPI。

## 12. 数据保护与运行要求

### 12.1 应用边界

- Markdown 渲染使用经过配置的清洗器，源码与编译日志按文本展示。
- 对上传、源码、分页、筛选、搜索和批量操作设置明确限制。
- 管理 API 每次执行权限检查，敏感字段使用显式响应 schema。
- 代理头只信任受控反向代理，Origin 校验使用配置中的外部站点地址。
- 会话、数据库、Redis、沙箱鉴权材料通过部署秘密注入。
- 缓存键区分公开与本人数据，公开缓存仅存可公开响应。

### 12.2 存储与保留

初始单机应用侧由 API 写入私有数据卷，Worker 只读挂载。生产判题主机只接收本次执行所需内容。扩容到多应用主机时，迁移为共享存储或 S3 兼容对象存储，保留 storage_key 接口。

题目和提交采用归档或受控删除，引用中的版本和测试集保留。编译日志截断存储，隐藏输出默认只保留受限诊断摘要。审计记录保留期限与备份保留期限写入运维配置。

每日备份 PostgreSQL、不可变测试集、语言配置和必要部署配置。加密保存秘密，备份定期进行恢复演练。初始恢复目标建议 RPO 24 小时、RTO 4 小时，采用实测记录验证。

### 12.3 观测

结构化日志贯穿 request_id、submission_id、run_id、attempt_token 的诊断标识。token 在日志中使用专用诊断摘要。记录提交受理、投递、领取、编译、测试点、发布和恢复事件。

基础指标包含 API 延迟、受理失败率、队列等待时间、运行时间、待判数量、SE 比例、自动重试次数、沙箱并行槽、CPU、内存和共享内存占用。健康检查区分 API 存活、数据库就绪、队列投递状态和判题服务可用性。

## 13. 分阶段实施

每阶段先确认输入和约束，再实现、运行检查、给出可复现验收记录。阶段通过后更新 `docs/IMPLEMENTATION_STATUS.md`，记录事实和剩余问题。

| 阶段 | 交付内容 | 通过条件 |
| --- | --- | --- |
| P0 规格定稿 | 状态、权限、DTO、manifest、比赛计分、锁版本方案 | 决策一致，接口与字段无歧义 |
| P1 基础与账号 | 仓库、数据库迁移、API、前端路由、会话、CSRF、管理员初始化 | 新环境启动，账号流程和越权校验通过 |
| P2 题库与后台 | 题面、标签、不可变版本、数据包验证、题库页面 | 管理员发布题目，普通用户看到正确版本 |
| P3 判题闭环 | 真沙箱、语言环境、发件箱、Worker、状态与重试 | C++/Python 真实 AC、WA、CE、TLE、MLE、OLE、RE，故障可恢复 |
| P4 刷题体验与练习榜 | Monaco、草稿、提交列表详情、个人页、榜单 | 浏览器走通完整刷题流程，重判后统计一致 |
| P5 比赛 | 报名、题面权限、时间边界、正式提交、ACM 榜 | 比赛时间和排名用例、赛后结算与重判通过 |
| P6 运行管理 | 批量重判、审计、运行概况、限流、备份恢复 | 可定位失败、恢复积压、重建统计、恢复备份 |
| P7 联调与上线 | E2E、故障注入、压测、部署手册 | 验收清单通过，记录环境与已知限制 |

P3 是第一个技术里程碑，建议在投入大量 UI 工作前完成。P5 完成后具备题目、排行榜、比赛的业务闭环，P6/P7 负责形成可运行交付。

### 13.1 进度估算

在一个执行者持续开发、及时修复和独立 Linux 环境可用的前提下，可暂按 4 到 6 周安排。P0/P1 约 3 到 4 天，P2 约 3 到 5 天，P3 约 5 到 8 天，P4 约 3 到 4 天，P5 约 4 到 6 天，P6/P7 约 4 到 6 天。该估算用于拆任务，实际进度依据阶段验收更新。

### 13.2 测试优先级

本项目明确要求为影响判题、权限、计分和故障恢复的关键行为编写测试。比较器和计分函数使用单元测试，数据库事务与权限使用 PostgreSQL 集成测试，判题使用真实 Linux/go-judge，用户闭环使用浏览器 E2E。

CI 将普通单元/数据库测试与需要特权隔离环境的沙箱集成测试分开运行。真实沙箱测试由受控 Linux runner 或明确的手动命令执行，报告标注实际环境与执行结果。

### 13.3 最终交付

- 可启动并有锁文件的前后端源码、迁移和部署文件。
- 应用与判题环境部署说明、配置示例、管理员初始化命令。
- 数据包样例、演示题目与可重复导入方法。
- 已执行的测试命令、结果、真实判题记录和容量报告。
- 数据备份与恢复步骤、评测故障恢复步骤、榜单重建方法。
- 已知限制、未通过的验收项及其影响。

## 14. 官方资料与复核要求

本文的业务规则属于项目约定。第三方接口和运行行为依据 2026-11-06 查阅的官方资料，实施时按锁定版本复核。

- FastAPI 的任务模型与后台任务用法。[FastAPI](https://fastapi.tiangolo.com/tutorial/background-tasks/)
- go-judge 的字段、单位、状态和部署访问控制。[go-judge API](https://docs.goj.ac/api)
- go-judge 的编译、运行、缓存回收示例。[go-judge Examples](https://docs.goj.ac/example)
- go-judge 的 rootfs、挂载配置与 cgroup 失败处理。[RootFS](https://docs.goj.ac/rootfs) [Configuration](https://docs.goj.ac/configuration)
- Celery 的确认、重投递与 Redis visibility timeout。[Tasks](https://docs.celeryq.dev/en/stable/userguide/tasks.html) [Redis](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html)
- SQLAlchemy 会话生命周期和并发约束。[SQLAlchemy](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)
- PostgreSQL 行锁和队列式消费。[PostgreSQL](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE)
- Vue 项目创建与 TypeScript 支持。[Vue](https://vuejs.org/guide/quick-start.html)
