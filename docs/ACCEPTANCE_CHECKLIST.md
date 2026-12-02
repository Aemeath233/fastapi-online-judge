# OJ 验收清单

每条勾选应有测试、日志、截图或人工操作记录。环境暂不可用时标注待验收，并写明环境条件与复现命令。本文中的性能值属于初始验收目标，P0 可依据明确的部署硬件调整并记录理由。

## A0 规格与环境

- [ ] 明确默认前端、数据库、队列、登录、语言、比赛赛制和榜单口径。
- [ ] API_CONTRACT 定义请求、响应、权限、时间格式、编号格式、状态与错误码。
- [ ] manifest 格式确定，有合法与非法样例。
- [ ] 明确当前目标评测、有效结果、执行 attempt 与重判 generation 的关系。
- [ ] 明确练习榜与比赛榜的同分、时间、罚时、重判和 SE 规则。
- [ ] 列出实际 Python、Node、Docker、Linux 和 cgroup 运行环境。
- [ ] 具体依赖版本和锁文件策略可执行，go-judge 版本与镜像可追溯。
- [ ] 实施状态文档与实际仓库相符。

## A1 基础与账号

- [ ] 全新 PostgreSQL 执行迁移成功，既有数据升级后仍可读取。
- [ ] 前端类型检查和生产构建通过，API 启动、live 和 ready 可访问。
- [ ] 配置缺失时产生明确错误，配置示例覆盖启动需要的变量。
- [ ] 用户注册、用户名规范化与并发唯一约束通过。
- [ ] 密码使用 Argon2id 保存，响应和日志无密码与完整会话材料。
- [ ] 错误密码返回一致错误，登录速率限制生效。
- [ ] 登录轮换会话，旧预会话失效，Cookie 属性与环境相符。
- [ ] CSRF 校验覆盖登录、注册、改密码、上传、报名、提交和管理写操作。
- [ ] 同一会话多个标签页获取 CSRF 令牌后，写操作继续正常通过。
- [ ] 退出当前会话、改密码撤销全部会话、禁用账号撤销会话均通过。
- [ ] 过期会话无权限，匿名预会话具备有效期与清理策略。
- [ ] 一次性重置凭据有短期有效期，使用一次后失效，完成后撤销旧会话。
- [ ] 普通用户访问管理 API 得到预期错误。
- [ ] 管理员初始化可重复检查，秘密输入与存储符合部署流程。

## A1R P1 审阅后修订

对应 `P1_REMEDIATION_PLAN.md`。本节通过后进入 A2，修订历史与实际验证记录写入 IMPLEMENTATION_STATUS。

### R1 测试隔离

- [x] 专用测试 Compose、独立 PostgreSQL/Redis 目标和 TEST_* 配置可重复启动。
- [x] 应用 settings、engine 与客户端首次导入前完成测试目标校验。
- [x] 业务环境变量存在时，测试目标仍由专用配置确定。
- [x] 测试配置缺失、目标重合或违反隔离约束时，在连接和清理前失败。
- [x] 建库、迁移、TRUNCATE、FLUSHDB、Celery 子进程均使用经校验的专用目标。
- [x] 测试前后的业务验证标记一致，专用资源清理范围可核验。

### R2 一次性凭据

- [x] 真实并发消费同一凭据，恰好一次 204、一次 422。
- [x] 仅成功请求的新密码可登录，既有会话撤销。
- [x] 已用、过期、无效凭据与串行重放得到契约错误。
- [x] 注入提交前失败后，凭据、密码与会话保持事务一致性。

### R3 会话恢复

- [x] 正式会话过期后，获取 CSRF 换发预会话并可重新登录。
- [x] 预会话过期后，注册与登录均可恢复。
- [x] 撤销记录与禁用账号遗留 Cookie 正确转换为匿名预会话。
- [x] 有效会话多标签页 CSRF 稳定，登录轮换与旧令牌失效正确。
- [x] 过期记录清理已提交，Cookie TTL 与实际会话一致。
- [x] 前端 CSRF 恢复最多重试一次，失败可见且可恢复。

### R4 限流

- [x] 同来源轮换自带 X-Forwarded-For，注册第 6 次返回 429。
- [x] 受信代理地址解析配置明确，直接请求和代理请求分别验证。
- [x] 登录具有独立账号和 IP 配额，跨来源与跨账号测试通过。
- [x] 默认值、配置示例、契约、Retry-After 与测试一致。

### R5、R6 前端状态

- [x] INVALID_CREDENTIALS 保留有效登录态，AUTH_REQUIRED/SESSION_EXPIRED 按规则处理。
- [x] 输错当前密码后修改昵称成功，纠正密码后改密成功并重新登录。
- [x] 已登录用户刷新公共首页与直接访问设置页，账号信息均正确恢复。
- [x] 匿名访问公共页与受保护页的导航行为正确。
- [x] 并发初始化共享请求，网络错误和 5xx 可重试。
- [x] 退出或登录轮换后的迟到初始化响应具有有效状态保护。
- [x] 浏览器记录覆盖上述状态，标明实际操作和结果。

### 交付检查

- [x] 原有 19 项回归及新增测试通过，记录实际测试数量与命令。
- [x] ruff、format、mypy、前端 type-check/build 通过。
- [x] 管理写接口对非管理员统一 404，覆盖缺少 CSRF 与错误 Origin。
- [x] health/ready 的契约、实现、测试与 OpenAPI 一致。
- [x] Windows 真实开发入口启动后 health/ready 返回 200。
- [x] API 契约、OpenAPI、前端生成类型、配置示例与状态记录同步。
- [x] 存在可回退的 P1 修订提交，报告逐项说明 R1–R6 的实际结果。

### 小修补充（2026-11-06 第二轮，针对提交 27630ae）

- [x] `initSession` 首次 CSRF 失败后释放 `initPromise`，下一次导航真正重新发起恢复（前端 vitest 回归 2 项：失败不抛出不伪造匿名 + 失败后重试成功；实测可捕获旧结构 getCsrf 仅 1 次的泄漏）。
- [x] 重置凭据取得行锁后用 `clock_timestamp()` 校验有效期，锁等待跨过有效期返回 422（后端回归 1 项：300ms 有效期 + 独立会话持行锁 500ms；实测换回 `now()` 得 204 放行从而失败）。
- [x] 完整检查复跑通过并记录命令与结果：后端 ruff/format/mypy/pytest **46 passed**，前端 `gen:api`（无 diff）/`test`（2 passed）/`type-check`/`build` 通过，浏览器走查 12/12 PASS。

## A2 题库、版本和文件

本节保留 `8e944b4` 的基础验收记录。当前审阅后修订要求见 A2R，Markdown 与 ZIP 路径语义由执行者按修订方案同步契约并补充证据。

> 验收日期 2026-11-06；证据：后端 `tests/test_admin_problems.py`、`tests/test_package_validation.py`、`tests/test_public_problems.py`（全量 **112 passed**），前端 `src/api/markdown.spec.ts`（6 passed），浏览器 `%TEMP%\oj_p2_walkthrough.py`（**12/12 PASS**，截图 `%TEMP%\oj_p2_walk`）。

- [x] 管理员可编辑、验证、发布题目，用户可按真实入口浏览。（走查 S1–S9：建题→编辑→上传→发布→退出→匿名列表→详情；`test_full_flow_publish_clone_immutability_archive`）
- [x] 题目编号、标题、题面、样例、标签、限制和语言准确显示。（`test_public_detail_shape` 断言 id/slug/标题/样例 ordinal/limits/语言/标签；走查 S8 渲染题面与样例）
- [x] 搜索、筛选、分页、空列表、错误状态和超限分页处理正确。（`test_public_list_shape_filters_and_validation`：难度/标签/关键字/分页/空列表/`page_size=101`→422；走查 S7）
- [x] Markdown 脚本、危险链接和 HTML 被正确清洗。（后端 `test_markdown_sanitized_on_patch`（`<script>`/`onerror`/`javascript:` 均不落库）；前端 `markdown.spec.ts` 4 项；走查 S8 DOM 内无 script/onerror/js 链接）
- [x] 发布版本保持不可变，编辑发布新版本，历史提交仍绑定旧版本。（`test_full_flow_...`：已发布 PATCH→409 `VERSION_NOT_DRAFT`、二次 publish→409、新建草稿克隆 v1 内容、发布 v2 后 `is_current` 切换且 v1 行保留）
- [x] 私有、草稿、归档题目各接口权限一致。（`test_hidden_problems_share_404_code`（三类统一 `PROBLEM_NOT_PUBLISHED` 404）；`test_admin_problem_routes_hidden_from_non_admins` 全管理路由匿名/普通用户 404；走查 S9/S11）
- [x] ZIP 超大小、实际解压超大小、超文件数、超测试点数得到明确错误。（`test_limit_errors` 三码 + `test_compression_bomb_rejected`（4 MiB 全零压缩率炸弹→413 `UPLOAD_TOO_LARGE`）+ zip 上限 413）
- [x] `../`、绝对路径、Windows 盘符、反斜杠变体、符号链接、特殊文件、重复规范化路径被校验。（`test_path_semantics` 7 变体→`PATH_INVALID`、`test_symlink_entry_rejected`、`test_non_regular_entries_rejected`（目录项/设备文件→`FILE_TYPE_INVALID`）、`test_duplicate_normalized_path`→`DUPLICATE_PATH`）
- [x] manifest 缺失、重复 id、文件缺失、输出缺失和错误 schema 得到定位错误。（`test_bad_json_and_missing_manifest`、`test_duplicate_case_id`、`test_missing_referenced_files`（input/answer 分码）、`test_manifest_structure_errors`/`test_case_structure_errors`（`SCHEMA_VIOLATION` 带 path））
- [x] 上传失败清理临时目录，原子发布失败可恢复。（`test_upload_invalid_package_leaves_no_residue`（`tmp/` 无 `upload_*`/`extract_*` 残留）；`storage.atomic_publish` 同内容复用与跨设备暂存改名；`test_atomic_publish_dedupes`）
- [x] 数据库事务失败后的孤立文件能在宽限期后回收。（`test_orphan_content_after_commit_failure_reclaimed_by_gc`（monkeypatch commit 抛错→内容目录成孤儿→`gc_test_data(grace=24)` 回收）；CLI `gc-test-data`）
- [x] 有历史引用的测试集和版本保留，垃圾回收校验引用。（`test_gc_removes_orphans_keeps_referenced`：被 `problem_versions.test_suite_id` 引用的套件与内容目录超期仍保留，仅回收无引用行/目录）
- [x] Nginx 静态 URL 和目录遍历均无法读取私有测试数据。（`deploy/nginx/oj.conf` 不含任何指向 `test_data_dir` 的 root/alias；容器实测：`/`、`/problems` 200；`/../data/testdata/manifest.json`、`/static/../../etc/passwd`、`/%2e%2e/` 用 `curl --path-as-is` 均 **404**，响应体无文件系统信息；`server_tokens off`）
- [x] 演示题目和样例数据包可重复导入。（`uv run python -m app.cli seed-demo` 首次输出 `problem_id=1 version=v1 suite=1 cases=2`；第二次输出「演示题目 a-plus-b 已是最新（v1，套件 1）」，无新增版本）

## A2R P2 审阅后修订

对应 `P2_REMEDIATION_PLAN.md`，基线为 `8e944b4`。A2 历史记录与本轮修订证据分别保留，通过本节后进入 A3/A4。
验收日期 2026-11-06；后端全量 **149 passed / 1 skipped**（原 112 + 新增 37），前端 **11 passed**（原 6 + 新增 5），浏览器 **7/7 PASS**。

### P2-R1 测试文件隔离

- [x] 应用配置首次加载前建立本轮独立临时存储目录和归属标识。（`tests/conftest.py` 在导入 app 前调用 `prepare_test_storage`：`%TEMP%/oj-p2-testdata-<rand>/` + `run.json`（purpose/run_id）+ `testdata/`；`test_test_storage_is_isolated`）
- [x] 测试目录与实际业务目录相等、父子重合或通过链接别名重合时，清理前校验失败。（`envcheck.check_storage_isolation` + `test_envcheck.py::test_storage_equal_to_business_rejected` / `test_storage_inside_business_rejected` / `test_business_inside_storage_rejected` / `test_storage_filesystem_root_rejected` / `test_storage_link_alias_rejected`（无符号链接权限时 skip））
- [x] 环境变量与项目 .env 的业务存储配置均纳入隔离检查。（`resolve_business_test_data_dir` 读取进程环境 > `backend/.env` > 默认 `data/testdata`，且在写入 `TEST_DATA_DIR` 覆盖之前比较；`test_prepare_test_storage_rejects_business_overlap`）
- [x] 用例、CLI 和 Celery 子进程按需要继承本轮目录与运行标识。（`test_subprocess_inherits_storage_space` 以独立 Python 子进程读取 `TEST_DATA_DIR`/`OJ_TEST_RUN_ID`/`run.json`，与实际目录一致）
- [x] 在独立临时空间验证业务标记经过测试 GC 后完整保留。（`test_business_storage_marker_survives_test_gc`：另一独立目录写入标记，执行测试内 GC 后字节摘要不变）
- [x] 成功、失败和取消后的清理范围可核验，原数据库与 Redis 隔离回归通过。（session 级 `test_storage_space` 结束清理并校验 run_id/临时根/业务目录；`cleanup_test_storage` 拒绝外来标记（`test_cleanup_rejects_foreign_marker` / `test_cleanup_refuses_foreign_or_outside`）；原 `test_envcheck.py` 数据库/Redis 隔离用例继续通过；每个测试后清空本轮 `content/` 与 `tmp/`）

### P2-R2 GC 与引用一致性

- [x] 上传、CLI、套件复用、草稿绑定、克隆/发布、GC 共用明确的跨进程协调规则。（`app/storage.storage_write_lock`：PostgreSQL 会话级 `pg_advisory_lock(hashtext(namespace))`，API/CLI 使用同一 `storage_lock_namespace`，测试每轮使用 `oj-test-<run_id>`；上传、`seed-demo`、`create_version`、`patch_version`（绑定/清空 test_suite_id）、`publish_version`、`gc_test_data` 全部接入）
- [x] 锁覆盖内容落位、引用建立、数据库提交和文件删除决定，顺序与异常释放有记录。（顺序：存储写锁 → Problem 行 → ProblemVersion 行；上传在锁内 `atomic_publish` + suite/case/audit 写入 + `commit`；路由在锁内提交；异常路径 `finally` 显式 unlock 并归还连接（`test_lock_released_after_exception`），同任务可重入（`test_lock_is_reentrant_in_same_task`））
- [x] GC 快照后上传复用超期内容的并发回归通过，套件和文件始终对应。（`test_gc_waits_for_upload_reuses_stale_content`：GC 在 `_snapshot_hook` 暂停，上传任务被锁阻塞；恢复后 GC 删除旧套件/目录，上传重新落位并提交；最终 201、套件行存在、目录存在、`tests/001.in` 可读）
- [x] 上传未提交、绑定旧套件与 GC 并发时，最终状态一致且错误符合契约。（上传落位后未提交时 GC 无法进入（锁内提交完成才释放），提交失败遗留目录进入宽限期 GC；绑定旧套件在锁内重新校验，套件行已被 GC 删除时返回 422 `VALIDATION_ERROR`（fields test_suite_id））
- [x] 多套件共享内容和历史版本引用均获得保护。（`test_shared_content_partial_gc_keeps_referenced`：同 `storage_key` 两个套件，仅无版本引用的行被删，内容目录保留；`test_gc_removes_orphans_keeps_referenced` 继续覆盖历史引用保留）
- [x] 提交失败、文件失败和回收中断后可重试，活动上传临时文件受到保护。（`test_gc_commit_failure_keeps_files`：注入 `commit` 异常 → `commit_failed=1`、行与文件均保留；恢复后重跑成功回收；`test_active_tmp_lease_protected`：租约期间 GC 不删、解除后回收）
- [x] 跨进程临时文件租约：一进程持租约时另一进程以 grace_hours=0 执行 GC，活动文件保留；持有者正常结束或异常退出后，文件按回收规则清理。（`tmp_lease` 改为 PostgreSQL 会话级 advisory lock（按解析后路径 `hashtextextended` 加锁），GC 用 `pg_try_advisory_lock` 核验；`test_cross_process_tmp_lease_blocks_gc`（独立子进程持租约 3s，GC 保留文件；正常退出后回收）与 `test_cross_process_tmp_lease_abnormal_exit_cleanup`（强杀后会话释放，GC 回收））
- [x] 至少一次独立进程验证锁互斥与异常退出后的释放。（`test_cross_process_lock_mutual_exclusion_and_release`：子进程持锁 1.5s，本进程等待 ≥1s 后取得，随后立即再次取得；`test_cross_process_abnormal_exit_releases_lock`：强杀持锁进程后 10s 内取得）
- [x] dry-run 与实际回收规则一致，报告可定位删除对象和失败结果。（dry-run 排除待删套件行后计算引用（与真实删除后一致）；计数 `tmp/suites/content` + `commit_failed` 由 CLI 输出；`test_gc_removes_orphans_keeps_referenced` 断言 dry-run 计数等于实际）

### P2-R3 版本不可变

- [x] PATCH 与 publish 在统一保护范围内刷新记录并检查 draft 状态。（`problem_service._lock_problem/_lock_version` 使用 `with_for_update()` + `populate_existing`；PATCH/publish 均先存储写锁再锁 Problem → Version，锁后重新判断）
- [x] 发布先提交、迟到 PATCH 返回 409，发布内容完整保留。（`test_late_patch_after_publish_returns_409`：持有旧 draft 对象调用 PATCH → 409 `VERSION_NOT_DRAFT`，库内发布题面不变）
- [x] 编辑先提交，发布使用并校验编辑后的题面、限制和测试集。（`test_publish_uses_edited_content`：发布返回编辑后的题面；`test_publish_after_suite_cleared_fails_validation`：清空测试集后发布 → 422 `TEST_SUITE_REQUIRED`）
- [x] 并发创建草稿恰好一个成功，另一请求返回 DRAFT_ALREADY_EXISTS。（`test_concurrent_create_version_exactly_one`：两独立会话并发 `create_version`，结果恰为 `ok` + `DRAFT_ALREADY_EXISTS`）
- [x] 并发发布恰好一次成功，审计与当前发布指针一致。（`test_concurrent_publish_exactly_one`：两并发发布 → `ok` + `VERSION_NOT_DRAFT`；`published_version_id` 指向版本且仅一条 `version.publish` 审计）
- [x] 历史版本和测试集引用保留，相关故障注入后状态一致。（`test_full_flow_publish_clone_immutability_archive` 覆盖 v1 保留与 v2 发布；上传提交失败注入见 R2）

### P2-R4 Markdown 保真

- [x] 契约明确 Markdown 源文保存与最终 HTML 清洗的语义，原 A2 断言同步修订。（`API_CONTRACT.md` §10 `statement_md` 改为“Markdown 原文，HTML 清洗由前端统一渲染入口完成”；`test_markdown_sanitized_on_patch` 已替换为 `test_markdown_source_fidelity` 与 `test_markdown_raw_html_stored_but_frontend_sanitizes`）
- [x] fenced/缩进代码、C++ 头文件、尖括号、运算符和行内代码保存读取一致。（`test_markdown_source_fidelity`：`#include <iostream>`、`#include <bits/stdc++.h>`、`1 < 2 && 3 > 2`、`vector<int>` 原样保存与发布后返回；无 `&lt;`/`&amp;`）
- [x] 重复保存和读取保持源码及实体语义稳定。（同上用例连续两次 PATCH 断言 `stored == payload`；前端 `markdown.spec.ts::重复渲染同一源文得到稳定输出`）
- [x] 真实 renderMarkdown 与 jsdom 验证危险 HTML/链接的最终 DOM 已清洗。（`markdown.spec.ts` 9 项：script/onerror/危险 href 清洗、合法 https 链接保留、DOM 文本断言）
- [x] 代码块内的攻击字符串作为代码文本保留并安全展示。（`markdown.spec.ts::代码块内的攻击字符串作为代码文本保留，不生成元素`：`pre` 内无 script/img 元素，文本含 `<script>alert(1)</script>`）
- [x] 管理预览、重新打开、发布与匿名详情经过浏览器验证。（`%TEMP%\oj_p2r_walkthrough.py` R2/R5：保存后刷新编辑器源码一致；匿名详情 `pre` 文本含 C++ 头文件、无 script/onerror/javascript: 链接；截图 `%TEMP%\oj_p2r_walk\`）
- [x] 既有损坏内容的处理范围和可信恢复来源已记录。（只读核对 dev 库 6 个发布版本 / 13 个草稿：无 `&lt;`/`&amp;` 污染（唯一 `#include` 命中为本次修复后的合法源文）；测试库为空。**无需恢复**；恢复来源约定为可信原文或原 ZIP 新建版本）

### P2-R5 ZIP 与落盘完整性

- [x] 构造字典与写文件前检查重复 manifest、同名条目和规范化名称重复。（`test_package._check_entry_collisions` 在 `by_name` 与落盘前执行；`test_duplicate_entry_name_rejected` / `test_duplicate_manifest_rejected` / `test_case_insensitive_alias_rejected`）
- [x] 大小写、尾随点/空格、设备名和文件/目录冲突按统一策略拒绝。（`_portable_entry_key`（NFC+casefold+尾随点空格+Windows 设备名）；`test_unportable_names_rejected` 4 变体 → `PATH_INVALID`；`test_file_directory_prefix_conflict_rejected` → `DUPLICATE_PATH`）
- [x] 错误响应含契约状态码与定位信息，失败暂存可清理。（422 `TEST_SUITE_INVALID` + `details.errors[].code/path`（`zip:<条目名>`）；`test_upload_invalid_package_leaves_no_residue` 断言 `tmp/` 无 `upload_*`/`extract_*` 残留）
- [x] 正常子目录与普通目录条目可处理，相同合法包可重复校验和上传。（`test_valid_subdir_package`、`test_directory_entries_accepted`；同包二次校验 `content_hash` 相同；`test_concurrent_uploads_same_content_share_key` 两个 201 共享 `storage_key`）
- [x] 每个测试点的大小、SHA256 与实际落盘文件逐项一致。（解压后 `_file_meta` 重算并与解压流摘要交叉校验（不一致 → `FILE_CONTENT_MISMATCH`）；`test_valid_flat_package` 对 4 个文件逐项比对；审计脚本核对 dev 库 28 个 case 文件 0 不一致）
- [x] 历史测试集只读核对结果和异常恢复方式已记录。（dev 库 7 个测试集 manifest 全部存在、28 条 case 摘要/大小与实际文件一致；异常恢复方式为从可信原始 ZIP 重新上传（内容指纹去重）并绑定新版本）

### 修订交付

- [x] 原后端 112 项、前端 6 项及新增回归通过，记录实际数量。（后端 **149 passed / 1 skipped**（新增：remediation 20 + package 8 + admin 2 + envcheck 8，含 skip 为符号链接权限）；前端 **11 passed**（新增 5））
- [x] ruff、format、mypy、前端 type-check/build 通过。（`ruff check` All checks passed / `ruff format --check` 55 files / `mypy app` Success 40 files / `gen:api` 无 diff / `type-check` / `build`）
- [x] 契约、OpenAPI、生成类型、配置和锁文件按实际变更同步。（`API_CONTRACT.md` §13.1/§13.4/§10 修订；OpenAPI 再导出（schema 无变化，`schema.d.ts` 无 diff）；`pyproject.toml` 移除 bleach → `uv.lock` 重新解析 71 包；`config.py` 新增 `storage_lock_namespace`）
- [x] 并发测试具有明确同步点与超时，修复前后行为差异具备证据。（Event/`_snapshot_hook`/子进程 stdout + `asyncio.timeout`；反向验证：R5 去掉条目扫描后重复条目被接受且落盘为后者、R3 去掉锁后刷新后迟到 PATCH 改写 published、R2 旧时序快照后上传复用内容被删除、R4 旧清洗器把 `#include <iostream>` 变为 `#include `、`1 < 2` 变为 `1 &lt; 2`）
- [x] 浏览器记录覆盖正常题面与恶意内容，原私有/归档访问规则通过。（`oj_p2r_walkthrough.py` 7/7 PASS：建题→保存代码→刷新源码一致→上传→发布→匿名代码/XSS→私有 404→归档）
- [x] 实施状态逐项回填 P2-R1 至 P2-R5，修订提交可回退，通过后将 P3 标记为待开始。（`IMPLEMENTATION_STATUS.md` 已回填；修订提交见对话交付，父提交 `8e944b4`）

## A3 判题正确性

验收日期 2026-11-06。**真实沙箱证据**：`tests/test_judge_real.py`（`OJ_REAL_JUDGE=1`，**25 passed**）；**测试替身/单元证据**：`tests/test_submissions.py` + `tests/test_judge_units.py`（**62 passed**）。真实环境：WSL2 Linux `6.18.54.1-microsoft-standard-WSL2`、cgroup v2（Docker 29.9.3）、go-judge **v1.14.0**、g++ **13.3.0**、Python **3.12.3**；判题镜像 `fastapi-oj-judge:1.14.0`，image id `sha256:ef9cf738d43e75f98c75476b299849a21c88776b25c614b17f8a718e5a004525`。真实 API→Dispatcher→Celery→Worker→go-judge 闭环另见 A4 的实测记录。

### A3.1 真实语言环境

- [x] 记录真实 Linux 内核、cgroup、go-judge、g++、Python 与镜像 digest。（见本节前言；`-no-fallback`、cgroup v2、`mount.yaml` 与判题镜像一起提交）
- [x] C++17 与 Python 3 的编译/解释器版本和页面显示一致。（`GET /languages` 返回 `g++ 13.3.0` / `Python 3.12.3`，与镜像 `g++ --version`、`python3 --version` 实测一致；前端展示入口在 P4/A5 复核）
- [x] 编译和运行都在真实沙箱执行，API 进程仅负责业务。（Worker 通过 REST 调用 go-judge；API 无沙箱代码；`test_real_cpp_verdict_table` 与真实端到端 AC）
- [x] C++ 编译一次，多点复用产物，完成后缓存回收。（`test_real_compile_once_and_cache_cleanup`：2 个测试点 `compile_runs=1`、`case_runs=2`，执行后 `/file` 缓存为空）
- [x] 编译失败缺少产物仍能得到 CE，缺少编译器等环境故障得到 SE。（替身 `CompileSpec(artifact=False)` → CE；`File Error/Internal Error` → `COMPILE_ENVIRONMENT_ERROR` SE；真实 C++/Python 语法错误 → CE）
- [x] Python 语法错误和运行错误采用文档约定的状态。（真实 `print 'x'` → CE、`raise SystemExit(3)` → RE）
- [x] CPU 纳秒与毫秒换算、字节与 MiB 换算经过测试。（`test_judge_units.py::test_ns_to_ms` 6 组边界、`test_bytes_to_mib`）
- [x] CPU、墙钟、内存、进程、输出和编译限制分别验证。（真实：CPU 死循环 TLE、`sleep` 墙钟 TLE、MLE（内存 268451840 = 256MiB+16KiB）、OLE、fork 受 `procLimit=16` 约束；`test_real_compile_limits_enforced` 用 64MiB 编译内存与 200ms 编译墙钟分别得到 MLE/TLE）

### A3.2 基础结果

| 用例 | 预期 | 实测 |
| --- | --- | --- |
| 正确 A+B | AC | AC（两测试点均 AC） |
| 正常退出但答案错误 | WA | WA，后续 SKIPPED |
| C++ 语法错误 | CE | CE，无逐点结果 |
| 无输出死循环 | TLE | TLE（CPU 限制） |
| 主动 sleep 超墙钟 | TLE | TLE（`sleep(10)` 对 3s 墙钟） |
| 实际持续触碰并使用超额内存 | MLE，按实际沙箱语义核验 | MLE（cgroup v2 内存峰值 268451840） |
| 持续输出超过上限 | OLE | OLE（输出文件触顶，SIGXFSZ/6MiB 截断样本） |
| 非零退出、段错误 | RE | RE（exit 3 / SIGSEGV 11） |
| 运行时危险系统调用 | RE，保留内部诊断 | 由 go-judge `Dangerous Syscall` 映射 RE（替身状态映射单测；生产默认 seccomp 策略） |
| 沙箱不可达或测试数据缺失 | SE，按规则有限重试 | 不可达 → 3 次 attempt 后 SE；数据缺失直接 SE（替身回归） |
| 首个测试点 WA，后面有多点 | WA，后续 SKIPPED | `test_worker_verdicts_and_skip_remaining` 与真实用例均验证 |

- [x] 每个结果有真实请求/响应或可重复自动化用例。（25 项真实沙箱测试 + 62 项替身/单元测试）
- [x] 正常退出后执行答案比较，go-judge Accepted 的语义处理正确。（AC/WA 均来自 `Accepted` + 比较器；`_map_run_result` 单测）
- [x] 空输入、空输出、无末尾换行、大输入和输出边界通过。（`test_real_empty_and_no_trailing_newline_and_large_input`（400KB 输入）、`test_real_large_output_boundary`（3MiB 输出））
- [x] token 比较覆盖多空格、制表、CRLF、Unicode 空格和 `1`/`1.0`。（`test_judge_units.py::test_compare_tokens` 9 组；真实 `test_real_token_whitespace_semantics` 覆盖制表符与 `1.0`）
- [x] exact 比较覆盖末尾空格、CRLF/LF 与原始字节差异。（`test_compare_exact` 6 组）
- [x] 非 UTF-8 stdout 保持字节语义，比较器可确定返回 AC 或 WA。（`copyOutCached` 二进制下载；`test_real_exact_non_utf8_bytes`：`\xff` AC、`\xfe` WA）
- [x] stderr 与编译日志超限行为一致，截断标记准确。（`test_compile_log_truncated_marker`：300KB stderr → `compile_log_truncated=true` 且长度 ≤ 256KiB）
- [x] 显示最大单点 CPU、最大内存与总 CPU，各字段来源清楚。（真实 AC 断言三项非空；运行结束按 case 结果聚合 `max_cpu_ms/max_memory_bytes/total_cpu_ms`）

### A3.3 隔离验证

- [x] 用户程序的网络请求无法访问外网、应用内网和宿主机管理接口。（`test_real_isolation_network_files_process`：8.8.8.8、172.17.0.1、169.254.169.254 全部 BLOCKED；judge 仅接入无默认路由的 `judge_net`，回环入口由独立代理转发）
- [x] 文件访问仅覆盖受控运行环境，应用秘密和整套答案无法被读取。（同一真实用例：`/mnt/d/.../backend/.env`、`/app/.env`、`/workspace/.env` 均 ABSENT；`/usr/bin` 只读；`/w` 为受限 tmpfs）
- [x] fork/线程耗尽测试受 procLimit 和执行槽保护。（真实 300 次 fork 在 `procLimit=16` 下完成且 `procPeak<=16`，未挂起）
- [x] 文件写满、无限输出和大内存测试后，后续正常提交仍可评测。（真实用例在填满 `/w`、OLE/MLE 之后再次运行 `print('ok')` 均 Accepted）
- [x] cgroup 初始化失败时按配置启动失败，可确认限制实际生效。（`-no-fallback` + `cgroup: host` + privileged；MLE 峰值与 256MiB+16KiB 一致，证明 cgroup 内存限制生效）
- [x] go-judge API 只有受控 Worker 网络能访问，鉴权与日志脱敏验证通过。（`judge_net` internal 无外网路由；`/run`、`/file` 需 Bearer，错误令牌 → 401；`/version` 无鉴权仅用于探活；应用与沙箱日志不含源码/答案/令牌）

## A4 可靠性、并发与重判

> 证据分类：**真实链路**——`test_judge_real.py` 25 项、真实 API→Dispatcher→Celery→Worker E2E、Redis 停机/恢复实跑、go-judge 重启实跑；**替身回归**——`test_submissions.py` 29 项（租约/attempt/代际/故障注入）。

- [x] submission、run 和 outbox 同事务成功或回滚。（`test_accept_creates_submission_run_outbox_atomically`；`test_accept_rolls_back_all_rows_on_commit_failure` 注入提交失败后三表均 0 行）
- [x] 同一幂等键相同内容返回原提交，不同内容返回冲突。（`test_idempotent_replay_conflict_and_missing_key`；缺键 422 `IDEMPOTENCY_KEY_REQUIRED`、异内容 409）
- [x] 比赛截止后重放已受理请求仍能取得原提交，权限继续校验。隔离 PostgreSQL／Redis 实跑 [P5 回归](../backend/tests/test_p5_remediation.py)，覆盖截止后原 202、报名资格丧失、禁用、CSRF、比赛取消、跨比赛冲突及独立幂等作用域。`test_submission_lock_wait_crosses_fixed_database_deadline` 验证锁等待跨过截止。`test_rollback_replay_uses_scalar_ids_and_returns_original_202` 触发真实唯一约束冲突并返回原响应。`test_rollback_without_record_reraises_original_integrity_error` 验证原异常保留。
- [x] 并发受理能够保持用户配额和提交频率限制。（`test_validation_permissions_and_pending_limit`：429 `PENDING_LIMIT_REACHED`；限流键分钟/间隔）
- [x] 发件箱发布失败后退避重试，过期领取能够恢复。（`test_dispatch_publish_failure_retry_and_success`：失败释放 claim 并记录 last_error，随后成功；`claim_token` 条件标记）
- [x] 发布成功但标记前崩溃，重复消息保持结果一致。（同一 run 并发执行两次：真实 `test_real_duplicate_messages_publish_once`（published+skipped、compile_runs=1）与替身 `test_worker_ac_publishes_effective` 幂等返回）
- [x] 两个 Worker 并发收到同一 run，仅一个取得有效租约。（`test_concurrent_claim_only_one_wins`：两个并发 claim 恰一个非空）
- [x] 心跳使用独立数据库会话，长测试点期间持续续租。（`test_heartbeat_renews_lease_and_detects_token_loss`：`session_factory` 独立会话、心跳时间前进；令牌被替换后 lost 置位）
- [x] Worker 编译后被强制终止，过期租约恢复并重新执行。（真实跨进程 `test_real_worker_killed_mid_run_recovers`：子进程在测试点之间被杀，`recover_once` 回队，父进程重跑 attempt=2 发布 AC）
- [x] Worker 测试点写入后崩溃，重试结果清理或隔离正确。（`test_lease_expiry_recovery_requeues_and_reruns`：写入旧 attempt 的 AC 行后过期租约，恢复时逐点结果清零）
- [x] 旧 token 的测试点写入、心跳和最终发布被拒绝。（`test_old_attempt_and_generation_cannot_publish` + 心跳令牌丢失用例：写入/发布均返回 false/200 无效果）
- [x] go-judge 重启后缓存失效，新的 attempt 从编译开始。（实测：重启后旧 fileId `copyIn` 返回 404；客户端归为可重试错误，新提交经完整链路 AC；替身 `test_worker_infrastructure_retry_then_success` 证明回队后重新编译）
- [x] Redis 不可用时数据库提交仍可被追踪，恢复后投递成功。（实测 `docker stop deploy-redis-1`：提交仍 202、run 保持 QUEUED；重启 Redis 后 Dispatcher 重投并由 Worker 判为 AC；`test_submission_survives_redis_outage` 覆盖 fail-open 与后续投递）
- [x] 模拟 Redis 消息丢失，QUEUED 扫描重新投递任务。（`test_message_loss_redelivery_for_long_queued`：已标记 published 但无新事件，60s 阈值后追加 `dispatch_seq=2`）
- [x] 确定性 CE、WA、TLE 等直接终结，临时故障有限重试。（真实 CE/WA/TLE 一次终结；不可达/FileError → `QUEUED` 重试；`test_worker_attempts_exhausted_to_se`）
- [x] 自动恢复达到上限产生可诊断 SE，停止自动循环。（第三次 attempt 失败 → `FINISHED+SE`、`internal_error_code` 保留、不再领取；租约上限同理 `LEASE_EXHAUSTED`）
- [x] HTTP 超时、沙箱墙钟、任务总预算与 Celery 时限层次正确。（`test_timeout_hierarchy`：单点墙钟 3s < HTTP 120s < 总预算 180s < soft 210s < hard 240s）
- [x] 多次并发重判 generation 单调且唯一，当前目标指向正确。（`test_concurrent_rejudge_exactly_one_wins`：202+409，恰 2 个 run）
- [x] 旧 generation 的迟到结果保留于历史，公开结果遵循当前目标。（`test_old_attempt_and_generation_cannot_publish` 与 `test_rejudge_generation_and_effective_switch`：旧代 FINISHED 保留，`current_run_id` 指向新代）
- [x] 重判期间旧 effective 结果可读，新结果发布原子切换。（同上：重判中 `effective_run` 为旧代 AC，新代完成后切换并 `rejudging=false`）
- [x] 重判最终 SE 时旧有效结果保留，页面标注失败与时间。（`test_rejudge_final_se_keeps_previous_effective`：current SE、effective 仍为初判 AC、`internal_error_code` 可诊断）
- [x] 批量重判限量、限速、幂等，单项错误可追踪。P6-R 修订后由 `test_batch_replay_precedes_rate_limit`、`test_batch_concurrent_same_key_creates_one_batch`、`test_batch_ids_out_of_bigint_range_rejected_before_writes` 在真实 PostgreSQL 17.6／Redis 7.4 验证：限流配额用尽后同键同内容返回原 200 且不新增行、不多计限流；同键异内容 409；新 key 429 且无批次/run/outbox/审计；并发同键两次 200、同一批次；`0`、负值、超 `bigint`、非数字 422 且无写入与限流消耗；最大合法编号按单项 `NOT_FOUND` 处理，已存在编号正常重判（generation 2）。单项失败码 `NOT_FOUND`/`REJUDGE_IN_PROGRESS`/`REJUDGE_CONFLICT` 与逐项审计沿用 P6 回归。

## A3R、A4R P3 审阅后修订

基线 `6cff64a`。本轮修复锁等待后旧 ORM 值、逐点写入令牌变更、Dispatcher 失败分支覆盖新 claim、发布前最坏运行预算四项；A3/A4 原有记录保留。

### R1 最终发布锁后刷新

- [x] 发布前先取得 submission → run 行锁，并用 `populate_existing` 刷新 identity map 后再判断资格。（`app/judge/locks.py` 统一锁助手；`_finish` 只先读取 submission_id 标量，不再复用锁前 ORM 对象）
- [x] 锁等待期间 run 已完成/目标代变更时，发布被拒绝且不覆盖当前值。（`test_publish_after_lock_wait_uses_current_state`：同步钩子在加锁前将 run 置 `FINISHED/AC`，`_finish` 返回 False，verdict 保持 AC 且 effective 仍为 NULL）
- [x] 领取、恢复、逐点写入与发布使用同一锁顺序（submission → run）。（`claim_run`、`recover_once`、`_write_case_result`、`_finish`、`_requeue_or_se` 均经 `locks.py`）

### R2 逐点写入令牌复核

- [x] 逐点写入先锁 submission → run，锁后复核 attempt_token、run 状态与 current_run_id，再写入结果。（`_write_case_result` 改为“锁后判断 + INSERT/ON CONFLICT”，不再依赖无锁 SELECT 条件）
- [x] 令牌已变更时拒绝旧结果。（`test_case_write_rejects_token_changed_before_lock`：锁前令牌变为 `new-attempt` 且状态 QUEUED，写入返回 False、结果表 0 行）
- [x] 写入持锁期间令牌变更被阻塞，写入完成后恢复流程再清理旧结果。（`test_case_write_holds_locks_against_token_change`：写入方在锁后同步点暂停，变更方 `lock_timeout=200ms` 抛 `OperationalError`；释放后写入成功 1 行，恢复清理后 0 行；全部 `wait_for` 5s 超时）
- [x] 旧 attempt 写入/发布拒绝与恢复清理继续通过。（既有 `test_old_attempt_and_generation_cannot_publish`、`test_lease_expiry_recovery_requeues_and_reruns`）

### R3 Dispatcher 失败分支与退避

- [x] 失败释放只匹配本次 claim（`id + claim_token + published_at IS NULL`），已被新 claim 取代时不做任何覆盖。（`_release_claim` 原子 UPDATE；`test_release_claim_backoff_and_superseded`）
- [x] 失败后按指数退避 + 抖动设置 `available_at`，不再立即重试。（`_dispatch_backoff_seconds`：1/2/4/8/16/30s 上限，抖动 `[0, 1]s`；`test_dispatch_backoff_grows_and_caps`、`test_release_claim_backoff_and_superseded` 实测延迟约 1s）
- [x] 大 attempt_count 不因指数运算溢出，结果始终有限且处于配置区间。（`test_dispatch_backoff_large_attempt_counts_stay_finite`：1025、10000、10^9 次；jitter=0 时恰为 30s，jitter=1 时 `[30,31]`；base/max 改为 2s/10s 时仍封顶 10s）
- [x] 并发双 Dispatcher 下，A 的失败不覆盖 B 的有效 claim；B 释放后计数与错误正确。（`test_failed_dispatch_does_not_clear_new_claim`：threading Event + 6/10s 超时；`claim_seconds=0` 使 B 可在 A 失败前重新领取；最终 `attempt_count=2`、`last_error=b-down`）
- [x] 失败后重试成功与已发布事件不重复投递。（`test_dispatch_publish_failure_retry_and_success`）

### R4 发布前最坏运行预算

- [x] 契约新增 `BUDGET_EXCEEDED`（422）并写明公式与已有题目的处理。（`API_CONTRACT.md` §1.6、§10.1）
- [x] 预算覆盖允许语言的实际限制、编译墙钟、测试点数与开销余量。（`app/judge/budget.py`：`compile + case_count × max(effective wall_ms) + overhead`；版本 limits 优先、缺失回退 profile defaults；`test_budget_formula_units`）
- [x] 发布超预算返回 422 详情；下调限制后可发布。（`test_publish_rejects_over_budget_and_accepts_after_limit_reduction`：60 点 × 3000ms + 20s + 5s = 205s > 180s；wall 降至 2000ms 后 145s 发布成功）
- [x] 已有发布题目不追溯阻断，新草稿发布重新校验。（`test_existing_published_problem_is_not_retroactively_blocked`：直接数据修复历史版本为 60000ms 后公开详情仍 200；克隆草稿发布返回 `BUDGET_EXCEEDED`，调整后发布成功）
- [x] 现网历史数据只读审计。（dev 库 6 个已发布版本，超预算 0；预算 180s、余量 5s）

### 修订交付

- [x] 新增回归均包含明确同步点与超时。（锁后/锁前钩子、threading Event、`asyncio.wait_for`、`lock_timeout=200ms`；无固定 sleep 轮询）
- [x] 后端全量、真实沙箱与前端门禁复跑通过。（后端 **221 passed / 26 skipped**；真实沙箱 **25 passed**；ruff/format/mypy；前端 `gen:api` 无 diff、**11 passed**、type-check、build）
- [x] 契约、配置示例与实施状态同步，修订提交可回退。（`API_CONTRACT.md`、`.env.example`、`IMPLEMENTATION_STATUS.md`；`022efeb` 后补修退避溢出，提交见交付说明）

## A5 刷题体验与练习榜

验收日期 2026-11-07。证据：后端 **229 passed / 26 skipped**、真实沙箱 **25 passed**、前端 **22 passed** 与构建通过；浏览器真实闭环 1 次 AC 全流程（6 张截图，含手机视口）。

- [x] Monaco、语言切换、草稿隔离、样例复制和提交按钮可用。（`CodeEditor.vue` + `/languages`；`drafts.spec.ts` 验证用户/题目/语言/上下文 5 种键互不覆盖；浏览器选择 A+B、编辑、提交成功）
- [x] 网络超时重试复用幂等键，成功受理后展示真实提交。（`submission.spec.ts`：网络失败两次发送同一键、业务错误不重试、内容变化换新键；受理后跳转 `/submissions/{id}` 并轮询真实结果）
- [x] 页面离开、隐藏、终态和登录失效时轮询正确收敛。（`runPolling.spec.ts` 3 项：FINISHED 后不再请求、RUNNING 每 2s、hidden 暂停/可见恢复；组件卸载 `dispose`；401 停止并提示）
- [x] 自己的源码与编译日志可读，他人访问权限正确。（P3 后端源码/详情权限回归；详情页仅 Detail 显示源码/日志，Summary 显示权限提示；浏览器本人源码可见）
- [x] 公开提交摘要字段无内部错误、存储路径和隐藏输出。（`test_public_submission_list_has_no_internal_fields` 断言摘要无 `source_code/compile_log/request_hash/internal_error_code`）
- [x] 同一道公开练习题反复 AC，去重通过数保持 1。（`test_profile_stats_dedup_and_superseded_effective`：同题 2 次 AC → `practice_solved=1`）
- [x] 多个有效 AC 中一个被重判为 WA，其余仍能贡献通过。（同用例：一条 effective AC → WA 后仍 solved=1/accepted=1）
- [x] 所有 AC 变为非 AC 后，通过题数回退。（同用例：两条均失效 → solved/accepted=0、`last_ac_at=null`）
- [x] 题目公开状态、归档和账号资格变化反映到练习榜。（`test_ranking_excludes_admin_disabled_and_archived`：禁用、归档后缓存失效并立即重算；`test_own_stats_include_private_and_contest` 验证私有题只进本人统计）
- [x] 练习榜排序、同分竞赛排名、零通过排序准确。（`test_ranking_order_ties_zero_and_include_zero`：rank `[1,1,3,4,4]`，`include_zero=false` 过滤零通过）
- [x] 比赛提交采用独立统计口径，练习榜遵循 practice 过滤。（榜单 SQL `context='practice'`；本人统计含 contest 用例）
- [x] 清空 Redis 缓存后，从 PostgreSQL 重建相同统计。（`test_ranking_cache_hit_rebuild_and_clear`：cache_hit false→true、flushdb 后重算一致、`rebuild_practice_cache` 覆盖；CLI `rebuild-rankings`）
- [x] 手机可阅读题面、查看结果和排名，桌面编辑器操作正常。（浏览器 390×844 视口题面与编辑器可用；桌面 1440×1000 提交/详情/榜单截图）

## A5R P4 审阅修订验收

验收日期 2026-11-07。修订基线 `839f60c`，父提交 `282b3c5`；补修基线 `aaf913b`。证据分类：**自动化实测**（后端 237 passed / 26 skipped；真实沙箱 25 passed；前端 47 passed）；**反向验证**（临时回退修复点 → 新增回归失败 → 恢复 → 通过）；**浏览器实测**（Playwright Chromium，30/30 检查通过，14 张截图）。

### A5R.1 P4-R1 草稿切换保存

- [x] 新编辑尚未自动保存时 C++ → Python → C++，恢复最新源码。（`ProblemDetailView.spec.ts`「未自动保存时切换语言，最新源码按旧键保存并可恢复」；切换前 `flushDraft(snapshotKey())` 写入旧键）
- [x] 连续快速切换，两种语言各自的编辑均保留。（同文件「连续快速切换保留两种语言各自的编辑」；浏览器 1a 真实 Monaco 编辑后立即切换并切回，源码含 `P4RDRAFTCPP`）
- [x] 待保存定时器在题目/身份切换时键与内容归属正确。（`scheduleSave` 捕获键与源码快照 + `pendingSave`；同文件「身份切换保存旧用户草稿并按新用户键加载」「题目切换保存旧题目草稿」；浏览器 2a–2c 站内切题、3a–3b 退出再登录另一账号）
- [x] 组件卸载后旧定时器无法向其他上下文写入。（同文件「卸载后旧定时器不再写入，已有草稿兼容且清空不影响其他键」）
- [x] 已有 localStorage 草稿可继续恢复；清空当前草稿不影响其他键。（同用例预置旧键并清空 C++ 键，Python 键保留；浏览器复用 P4 已存在的 `oj:draft:v1` 键）
- [x] 源码保存/恢复逐字符一致，覆盖空串、中文、换行、C++ 模板与尖括号。（`drafts.spec.ts`「保存与恢复逐字符一致（空串、中文、换行、C++ 模板与尖括号）」）
- [x] localStorage 配额/隐私模式失败时不阻断编辑。（`drafts.spec.ts`「localStorage 写入失败时不抛出，编辑可继续」）
- [x] 异步题面迟到返回不改变当前题目与草稿上下文。（`ProblemDetailView.spec.ts`「旧题面迟到返回不覆盖已切换的题目上下文」；`load` 捕获 `generation` 并在 `getProblem`/`getLanguages` 后校验 `route.params.slug`）
- [x] 反向验证：临时移除切换语言前的 `flushDraft` → 2 项失败（旧键为 `null`、连续切换恢复模板）；恢复后 6 passed。

### A5R.2 P4-R2 请求生命周期与轮询

- [x] 旧代成功响应失去写入资格，新代不被旧 FINISHED 停止。（`runPolling.spec.ts`「旧代 FINISHED 不污染新代，新轮询继续」；`generation` + `inFlightGeneration` + `finally` 代次校验）
- [x] 旧错误与旧 401 不影响新代；当前代普通错误按既定策略继续轮询。（同文件「旧代错误与 401 不影响新代」「当前代错误交给调用方处理，普通错误继续轮询」）
- [x] 详情 #1 → #2 先返回 #2、再返回 #1 迟到详情，页面始终显示 #2。（`SubmissionDetailView.spec.ts`「详情 #1 迟到 FINISHED 不覆盖已显示的 #2，轮询保持在新提交」）
- [x] 旧源码响应晚于新源码响应，最终展示新提交源码。（同文件「源码 #1 迟到返回不覆盖 #2 已显示的源码」；`loadSource(id, generation)` 校验提交编号）
- [x] 详情迟到错误不覆盖新提交，也不显示错误提示。（同文件「详情 #1 迟到错误不覆盖 #2，也不显示错误提示」）
- [x] 同一当前代至多一个在途请求；隐藏/可见不并行、不累积定时器。（`runPolling.spec.ts`「同代在途请求期间隐藏/可见不并行、不累积定时器」「页面隐藏时暂停，可见后立即恢复」）
- [x] FINISHED、主动停止、卸载、当前代 401 各自收敛；401 由详情调用方停止并提示。（`runPolling.spec.ts`「终态后停止且不再请求」「主动停止后清理定时器与监听器」；`SubmissionDetailView` 对 `AUTH_REQUIRED/SESSION_EXPIRED` 调用 `stopPoll`）
- [x] 60 秒后降频为 5 秒（原 30 秒实现与文档同步改为 60 秒）。（`runPolling.spec.ts`「60 秒后降频为 5 秒」；`slowAfterMs` 默认 60000，`API_CONTRACT` §5）
- [x] 幂等提交流程保持：网络重试复用同一次受理键，内容变化换新键。（`submission.spec.ts` 4 项，未改动）
- [x] 卸载边界：初始详情挂起 → 卸载 → 迟到 RUNNING 不更新状态、不发起源码请求、不重新 `startPoll`；迟到错误与迟到源码同样不产生新请求。（`SubmissionDetailView.spec.ts` 卸载边界 3 项：迟到 RUNNING、迟到错误、挂起源码；`disposed` + `loadGeneration += 1` 在 `onBeforeUnmount` 撤销详情/源码/轮询资格）
- [x] 浏览器可见性实测：RUNNING 详情轮询 3 次 → 隐藏 3 秒无新增 → 可见恢复 +2 次 → 卸载无新增 → 真实 FINISHED 后无新增（浏览器 9a–9d；反向返回以自动化确定性时序为主要证据）
- [x] 反向验证：临时移除成功路径 `myGeneration !== generation` 判断 → 「旧代 FINISHED 不污染新代」失败（新轮询被停止）；恢复后 9 passed。补修前在 `aaf913b` 上运行卸载新用例 → 迟到 RUNNING 触发第二次详情请求（2 次），修复后为 1 次。

### A5R.3 P4-R3 公开账号资格

- [x] 公开个人页、公开统计、公开 solved 与练习榜统一目标资格 `role=user && status=active`。（`app/api/users.py` 两处 404 条件；`rankings.py` SQL `WHERE u.role='user' AND u.status='active'`）
- [x] 管理员存在真实有效 AC 时，`GET /users/{admin}` 与 `/solved` 均 404；本人仍可读 `/users/me`。（`test_admin_public_profile_and_solved_are_hidden`；dev API 实测 `walkadmin` 两项 404、`/users/me` own_stats 可读）
- [x] 匿名、本人（管理员）、其他用户、管理员访问同一公共入口时资格判断一致；不存在账号同形 404。（同用例以匿名 `client`、普通用户、管理员三种调用者遍历，并断言不存在账号两个入口 404）
- [x] 禁用账号公开页与 solved 404，排行榜剔除；启用后恢复。（`test_ranking_excludes_admin_disabled_and_archived`、`test_solved_problems_dedup_and_order`）
- [x] 普通用户与管理员 `/users/me` 均可读取本人统计，他人私有统计边界不变。（同用例普通用户 `own_stats` 断言；`test_own_stats_include_private_and_contest`）
- [x] 前端管理员“我的”页面走 `/users/me`：展示基础资料、本人统计与准确说明；普通用户保留公开统计 + 本人统计两套口径。（`ProfileView.spec.ts` 5 项：管理员自视图不调用公开接口、普通用户双口径、查看他人、管理员查看他人、管理员访问自己用户名的公共页仍 404；浏览器 6a–6c、10a–10b）
- [x] 契约先改：`API_CONTRACT` §3.1 明确普通启用账号资格与统一 404，§11.1 与 §3.1/§8 对齐，§8 补缓存一致性说明。
- [x] 反向验证：临时移除 `user.role != "user"` → 管理员公共页返回 200、用例失败；恢复后 16 passed。

### A5R.4 P4-R4 缓存失效与并发回填

- [x] 精确复现“计算旧快照 → 归档并完成失效 → 旧计算回填”，后续当前代与数据库一致且首次 `cache_hit=false`。（`test_old_snapshot_cannot_backfill_after_invalidation`；Redis generation 推进 + `rankings:practice:v1:g:<token>` 版本化键）
- [x] 账号禁用、题目转私有、重判结果变化的失效路径均核对；至少再覆盖一种失效与回填交错。（`test_ranking_excludes_admin_disabled_and_archived`、`test_publish_and_rejudge_invalidate_ranking_cache`；浏览器 11b–11f 禁用/启用、转私有/恢复公开后 `solved` 1→0→1）
- [x] CLI 重建与失效交错，旧重建不覆盖新代。（`test_rebuild_during_invalidation_uses_current_generation`：旧代写入后 `rebuild_practice_cache` 捕获当前代，返回 5 条且 alice solved=0）
- [x] 多个缓存未命中并发完成时排序、竞赛排名、分页与 `include_zero` 正确。（`test_concurrent_cache_misses_are_consistent`：5 路并发，rank `[1,1,3,4,4]`、total=5）
- [x] Redis 清空后旧计算不能污染重建后的当前缓存。（`test_flushed_redis_rejects_old_generation_backfill`：flushdb 后随机新代 ≠ 旧代，旧代写入不被读取）
- [x] 旧格式缓存（无 generation）按未命中重建并清理旧键。（`test_legacy_cache_format_rebuilt_and_cleared`：伪造 `rankings:practice:v1` 旧快照，返回事实数据且旧键删除）
- [x] Redis 不可用时回源 PostgreSQL、`cache_hit=false`；失效失败返回 false 并记录脱敏日志。（`test_redis_unavailable_serves_database_and_invalidate_failure`）
- [x] 至少一项跨进程验证，证明协调状态由共享 Redis 承载。（`test_generation_is_shared_across_processes`：子进程读取同一代次，失效后子进程读到新代次）
- [x] 15s TTL、`generated_at`/`rule_version`/分页信封与事实 SQL 口径不变。（`rankings_cache_seconds=15`；`test_ranking_cache_hit_rebuild_and_clear`、`test_ranking_order_ties_zero_and_include_zero`）
- [x] 失效发生在数据库事务提交之后；发布、归档、可见性、禁用/启用、CLI 均核对实际调用路径（`admin.py`、`admin_problems` 发布/归档、`cli.py rebuild-rankings`）。
- [x] 反向验证：临时改回“只删当前键、不推进代次” → 「旧快照回填」`solved=1` 断言失败；恢复后 16 passed。

### A5R.5 门禁、浏览器与交付

```text
cd backend
uv run --frozen ruff check .                     # All checks passed!
uv run --frozen ruff format --check .            # 80 files already formatted
uv run --frozen mypy app                         # Success: no issues found in 57 source files
uv run --frozen python -u -m pytest -q           # 237 passed, 26 skipped
$env:OJ_REAL_JUDGE='1'; uv run --frozen python -u -m pytest -q tests/test_judge_real.py
                                                 # 25 passed

cd frontend
pnpm gen:api                                     # 重新生成 schema.d.ts，无 diff
pnpm test                                        # 8 files / 47 tests passed
pnpm type-check                                  # 通过
pnpm build                                       # 通过（Monaco chunk 2.29MB 体积告警）
```

- [x] 浏览器环境：Vite `http://localhost:5173`、API 8000、Dispatcher、Celery `--pool=solo`、真实 go-judge（`deploy-judge-1` healthy）。脚本 `%TEMP%\oj_p4r_walkthrough.py`，截图 `%TEMP%\oj_p4r_walk\` 14 张，30/30 检查通过。
- [x] 真实 AC：普通用户提交带标记 C++ → 提交 #8 → FINISHED/AC，详情显示源码与 CPU/内存；提交列表含 `#8`（截图 `4-submission-ac`、`5-submissions`）。
- [x] 草稿：语言即时切换（`1-draft-language`）、题目切换（`2-draft-problem`）、身份切换（`3-draft-identity`）。
- [x] 可见性：RUNNING 拦截下隐藏暂停、可见恢复、卸载停止、真实终态停止（`9-visibility`）。
- [x] 个人页：普通用户双口径（`6-profile-user`）、管理员本人统计（`10-profile-admin`）、管理员公共入口 404（`10-admin-public-404`）。
- [x] 榜单失效：禁用/启用账号、题目转私有/恢复公开，均即时重算（`11-ranking-private`、`11-ranking-restored`）。
- [x] 手机 390×844：题面/编辑器无横向溢出、提交详情与榜单可读（`8-mobile-*`）；修复 `.app-main` `box-sizing: border-box` 与题面/编辑器 `min-width: 0`。
- [x] 契约、生成类型与锁文件：`API_CONTRACT.md` §3.1/§8/§11.1 更新；`docs/openapi.json` 与 `schema.d.ts` 无变更；前端仅新增 `@vue/test-utils@2.4.6` 并更新 `pnpm-lock.yaml`，后端 `uv.lock` 不变。
- [x] 临时文件清理：测试使用 `tests/conftest.py` 的每轮临时目录；浏览器截图与脚本仅在系统 `%TEMP%`；工作区无测试产物。
- [x] 状态与提交：`IMPLEMENTATION_STATUS.md` 记录 P4-R 完成、R2 卸载边界补修、实际命令/数量、可逆决策与边界；保留规划文档改动，新增 P4-R 可回退提交及 R2 卸载边界补修提交（提交号见交付摘要）。

## A6 比赛

验收日期 2026-11-07。证据：后端 **254 passed / 26 skipped**（`tests/test_contests.py` 17 项）、真实沙箱 **25 passed**、前端 **50 passed**；浏览器 3 普通账号 + 1 管理员 + 3 道题完整演练，13/13 检查与 3/3 管理端检查通过，10 张截图（`%TEMP%\oj_p5_walk\`）。

### A6.1 时间和权限

- [x] 创建、发布、取消及派生时间状态正确。（`test_admin_contest_create_publish_and_lock`、`test_admin_contest_publish_validation`；浏览器管理端发布/取消截图 `9-admin-contest-published`、`10-admin-contest-cancelled`）
- [x] 报名开闭时间、重复报名、赛前取消、禁用账号规则正确。（`test_registration_window_duplicate_cancel_and_reregister`：窗口内 201、重复 409、取消 204、再报名 201、窗口外 409、禁用账号 401/403）
- [x] 赛前通过比赛、题库、版本与提交接口查询，私有题面保持权限边界。（`test_problem_access_matrix_and_private_problem`：赛前匿名/登录 403、管理员 200；`/problems/{private}` 404；进行中匿名 401、未报名 403、报名 200）
- [x] 恰好 start_at 可以受理，恰好 end_at 结束受理。（`test_submission_window_exact_start_end_and_lock_wait` 以数据库时钟固定 `start_at` 受理、`end_at` 返回 409 `CONTEST_ENDED`）
- [x] 截止前受理、赛后完成的提交参与正式排名。（`test_submission_before_end_counted_after_end`：`submitted_at < end`、`finished_at > end` 仍 solved=1）
- [x] 客户端时间错误或绕过倒计时，服务端仍按数据库时间检查。（提交服务只读取 `clock_timestamp()`；`test_submission_window...` 与锁等待用例均不依赖客户端时间）
- [x] 锁等待跨越截止时间后使用实际数据库当前时间重新校验。（`test_submission_window_exact_start_end_and_lock_wait`：持锁事务以数据库时钟把 `end_at` 推到过去，等待中的提交取锁后返回 409；`_lock_contest` 使用 `populate_existing` 刷新陈旧配置）
- [x] 题目、版本、语言白名单与比赛关系经过服务端验证。（`test_admin_contest_publish_validation`、`test_contest_submission_eligibility_and_language_whitelist`：未报名 403、语言白名单 422、非比赛题目 404）
- [x] 开始后的时间、题目版本和计分规则锁定。（`test_admin_contest_create_publish_and_lock`：`now >= start_at` 后 PATCH 409 `CONTEST_STARTED`；比赛提交绑定 `contest_problem.problem_version_id`）
- [x] 管理员测试提交单独标记，榜单根据正式提交计算。（`test_admin_test_submission_is_not_official`、`test_acm_standings_scoring_pending_and_se`；前端详情与列表显示“测试提交”徽标，浏览器 `7-admin-test-submission`；榜单不含 admin）
- [x] 赛后登录用户可以在比赛上下文回顾，公开题库发布单独控制。（`test_problem_access_matrix_and_private_problem`：ended 匿名 401、登录未报名 200；私有题 `/problems/{slug}` 始终 404，需管理员单独发布）

### A6.2 固定计分样例

以比赛开始时间为零，罚时 20 分钟。

| 输入记录 | 预期 | 证据 |
| --- | --- | --- |
| A 在第 10 分钟 AC | 解题 1，罚时 10 分钟 | `test_multiple_ac_and_three_wa_rules`（A 最早 AC +10 → 600s） |
| A 第 5 分钟 WA，第 10 分钟 AC | 解题 1，罚时 30 分钟 | `test_acm_standings_scoring_pending_and_se`（alice A = 1800s） |
| A 第 5 分钟 CE，第 10 分钟 AC | 解题 1，罚时 10 分钟 | 同用例 alice B：CE 不计罚时，AC +30 → 1800s |
| A 第 5 分钟 SE，第 10 分钟 AC | 解题 1，罚时 10 分钟，SE 单独统计 | `carol` A：SE 不罚、`se_count=1`；`test_acm...` 断言 |
| A 连续 3 次 WA | 解题 0，罚时 0，错误次数 3 | `test_multiple_ac_and_three_wa_rules`（B 题 failed、attempts=3、penalty=0、wrong_count=3） |
| A 第 10 分钟 AC，第 15 分钟 WA | 解题 1，罚时 10 分钟 | `test_acm...` alice C：AC +50 后 WA +55，罚时 3000s |
| A 第 10 分钟 AC，第 15 分钟 AC | 使用第 10 分钟 AC | `test_multiple_ac_and_three_wa_rules`（A 两次 AC → 600s） |
| 前序 WA 重判成第 5 分钟 AC | 最早 AC 和罚时重算 | `test_rejudge_changes_standings_and_cache_rebuild`（alice 6600 → 5100） |
| 最早 AC 重判为 WA，之后仍有 AC | 使用后续 AC 并重算之前错误次数 | 同一用例 bob A：AC→WA 后 solved=1、罚时 2400s |

- [x] WA、TLE、MLE、OLE、RE 都参与首次 AC 前罚时。（`test_penalty_verdicts_before_first_ac`：5 类各 1 次 → 600 + 5×1200）
- [x] `(submitted_at, submission_id)` 排序在同时间提交时确定。（`test_same_timestamp_order_by_submission_id`：同一时刻 2 WA + AC → attempts=2、罚时 3000s）
- [x] 排名按解题数、罚时、最后一次计分 AC 时间排序，完全同分并列。（`test_acm_standings_scoring_pending_and_se`：alice 3 题第一；bob/dave 完全同分并列；`test_ranking_order...` 竞赛排名）
- [x] 零通过选手、待判选手、管理员和禁用账号的榜单资格一致。（同用例 erin 零通过入榜、carol 待判入榜、root 测试提交不入榜；`test_disabled_user_filtered_from_standings` 禁用 alice 后移除）
- [x] pending、SE 和重判中状态在榜单正确标记。（`test_acm...`：carol pending=1、se_count=1、unresolved=1；`provisional=true`；重判创建 QUEUED 期间保留旧 effective）
- [x] SE 人工确认记录操作者、时间和原因，原始评测状态继续可追溯。（`POST /admin/judge-runs/{id}/acknowledge-system-error`；`test_acm...` 断言 `verdict=SE` 保留、`se_acknowledged_by/at/reason` 写入、unresolved 归零）
- [x] 结算中、已结算与赛后重判触发的状态准确。（同用例：SE 确认后仍有 pending → 临时榜；待判完成后 `provisional=false`、`pending_count=0`）
- [x] 重建缓存与直接查询得到相同排名，多个字段来自一致快照。（`test_rejudge...`：`rebuild_contest_standings` 与 `get_standings` 一致；Redis flush 后重算一致；CLI `rebuild-contest-standings`）
- [x] 3 个普通账号、1 个管理员、3 道题完成完整比赛演练。（浏览器 13/13：报名 → 三题提交 → 榜单；实际排名 u1 rank1 solved3 penalty 554s、u3 rank2 703s、u2 rank3 1843s，`provisional=false`，admin/测试提交不入榜）

### 浏览器比赛演练记录

```text
环境：Playwright Chromium；Vite 5173；API 8000；Dispatcher；Celery --pool=solo；真实 go-judge
脚本：%TEMP%\oj_p5_walkthrough.py、%TEMP%\oj_p5_admin_walk.py
截图：%TEMP%\oj_p5_walk\（10 张：提交详情、比赛列表/详情/未开始、提交列表、榜单、
      管理员测试提交、管理列表/发布/取消）
流程：管理员创建并发布进行中比赛（3 题）→ 3 普通账号报名 → 各自提交（u2 A 先 WA 后 AC）
     → 比赛详情/题面/提交列表 → 榜单 → 管理员测试提交（标记“测试提交”，不入榜）
     → 管理端发布草稿比赛、取消未开始比赛
```

## A6R P5 审阅后补修

第一轮修订基线为 `b625864`，实施步骤见 [P5_REMEDIATION_PLAN.md](P5_REMEDIATION_PLAN.md)。收尾以 `adae713` 为基线，见 [P5_REMEDIATION_FOLLOWUP.md](P5_REMEDIATION_FOLLOWUP.md) 与 A6R.7。每项附测试名或实际运行证据。

### A6R.1 榜单失效与 Worker 连接

- [x] 热缓存下正式提交 202 后立即计入待判。确定性 SE 与重试耗尽 SE 刷新榜单。`test_board_refreshes_after_accept`、`test_terminal_se_invalidates_contest_board`、`test_retry_exhausted_se_invalidates_contest_board` 在目标隔离栈通过。
- [x] 报名及账号资格变化推进代次，重判创建、SE 确认与失权 run 符合原语义。实跑 `test_registration_and_account_status_invalidate`、`test_acm_standings_scoring_pending_and_se`、`test_stale_run_does_not_advance_generation` 及重放用例。
- [x] 同一 Celery Worker 连续完成两条真实判题并各自刷新榜单。`test_same_worker_processes_two_real_judge_runs` 在 `OJ_REAL_JUDGE=1` 下通过。Redis 探针 `test_real_worker_handles_two_sequential_tasks` 与循环切换回归 `test_worker_redis_survives_sequential_task_loops` 单独通过。

### A6R.2 重建与一致快照

- [x] GET 与 CLI 统一先取得代次，再在 REPEATABLE READ 快照中重读比赛与事实。`test_rebuild_does_not_publish_old_snapshot_to_new_generation`、`test_consistent_snapshot_during_concurrent_change` 在目标栈通过。
- [x] `test_cache_miss_hit_flush_and_rebuild` 验证未命中、命中和隔离 Redis 清空后重建结果一致。

### A6R.3 计分与状态计数

- [x] 同题的两条待判分别计数，首次 AC 后的 CE、SE 计数准确，罚时保持原值。`test_counts_after_first_ac`、`test_unsolved_wrong_count_and_pending` 在目标栈通过，纯计分 7 项通过。
- [x] 确认 SE 后保留 SE 计数并减少未确认数。`test_counts_after_first_ac` 与 `test_contests.py` 的重判、计分、资格过滤回归通过。

### A6R.4 赛中报名

- [x] `frontend/src/views/ContestDetailView.spec.ts` 6 项 Vitest 全通过：报名后重取题目并清除提示、连点只发一次、加载失败保留已报名并可重试、切比赛/卸载后迟到响应不改写页面、赛前只显示数量。
- [x] 隔离测试栈与 Chromium 实跑。赛前仅显示数量。赛中报名返回 201，题目原页出现，打开题面后用 Monaco 提交返回 202，并跳到提交详情。

### A6R.5 截止时间和重放授权

- [x] `test_four_window_boundaries_with_fixed_clock` 覆盖四个起止临界点。`test_submission_lock_wait_crosses_fixed_database_deadline` 在真实 PostgreSQL 行锁等待跨过固定截止后得到 409，三表行数不变。
- [x] A4 的正常重放、权限拒绝、异哈希冲突和真实唯一约束回滚用例已在目标栈通过。`tests_unit/test_contest_replay_rollback.py` 3 项通过。

### A6R.6 交付

- [x] 后端 Ruff、格式检查、mypy 通过。前端 Vitest 56 项、type-check 和临时输出目录构建通过。OpenAPI 与仓库文件一致。
- [x] 后端仓库全量、真实沙箱、两次真实 Worker 判题及浏览器走查通过。命令与结果见 IMPLEMENTATION_STATUS 的 P5-R 独立验收记录。

### A6R.7 `adae713` 收尾复核

- [x] 个人待判按提交计数。两条目标栈计分回归和 7 条纯计分回归通过。
- [x] Dispatcher 写入 `FINISHED/SE/LEASE_EXHAUSTED` 后热榜立即刷新，旧有效 AC 保留，重复扫描保持缓存代次。`test_dispatcher_lease_exhaustion_refreshes_and_keeps_effective` 通过。
- [x] 同账号跨比赛幂等键冲突为 409，普通截止重放原 202，取消后原账号重放为 409。真实唯一约束冲突回滚、拒绝与只读重放均按 A4 条目的定向用例通过。
- [x] 回归夹具已能执行到实际断言。重试耗尽、固定截止行锁、报名与账号变化代次、回滚原响应和 Redis 探针均随仓库全量通过。
- [x] 同一 Worker 进程完成两条真实 `oj.judge_run`，两条均 AC，缓存代次各自更新，解题数 1 → 2。`test_same_worker_processes_two_real_judge_runs` 通过。
- [x] 目标 PostgreSQL／Redis 的后端全量通过，真实沙箱和浏览器证据见实施状态。A4 与 A6R 已回填，P6 待开始。

## A7 维护与恢复

以下为 `de25635` 原交付记录。独立复核发现的失败边界见 A7R，P6 收尾以 A7R 和 A4 相关条目的实测为准。

- [x] 管理后台能追踪队列、任务、SE 和沙箱健康。`GET /admin/overview` 返回待判/排队/运行/重试/未投递/最久等待/未确认 SE/最近 SE/go-judge 探测；`GET /admin/judge-runs` 按 state/verdict/submission/contest 过滤；前端 `/admin/ops` 展示概览、SE、批量重判、重建与审计。回归 `test_overview_reports_queue_se_and_judge`、`test_audit_logs_and_judge_runs_filters`。
- [x] 管理写操作记录操作者、对象、时间、原因和必要摘要。批次写 `rejudge.batch` 与逐项 `submission.rejudge.batch`；重建写 `rankings.rebuild`；`GET /admin/audit-logs` 可按 action/actor/object/时间过滤。回归 `test_batch_rejudge_success_partial_idempotency_and_progress`、`test_rebuild_practice_and_contest_standings`。
- [x] 日志可通过 request/submission/run 关联，秘密字段脱敏。HTTP 响应含 `X-Request-Id`，结构化日志含 `request_id/run_id/submission_id/attempt/outcome`；`docs/OPERATIONS.md` §2.2 列出事件与脱敏边界；日志不输出密码、会话令牌、CSRF、源码、隐藏测试数据或存储路径。
- [x] 队列积压、沙箱故障、重试上限和错误率有可操作诊断。`docs/OPERATIONS.md` §3 给出 go-judge 不可用、Redis 重启、Worker 退出、SE 突增、积压的处理步骤；overview 的 `retrying_runs`/`oldest_queued_seconds`/`unpublished_outbox` 对应上述场景。
- [x] PostgreSQL、测试集和语言配置备份完成，引用内容一致。2026-11-20 实测 `deploy/backup/backup.sh`：`db.dump` 81,147 B、`testdata.tar.gz` 448 B、`manifest.json` SHA256/计数/alembic `0005_ops`/git commit；语言配置在数据库转储内；恢复脚本核对 `test_suites.storage_key` 内容目录存在。
- [x] 从备份恢复到新环境后，题目、提交、比赛与源码可读。实测恢复到 `oj_restored`（PostgreSQL 17.6）+ 新测试数据目录，API 读取题目 `P6 备份演练 A+B`、比赛 `P6 备份演练赛`、提交详情 AC、源码含 `int main`、比赛榜 solved=1，全部 200。
- [x] 恢复后清空并重建缓存，榜单一致，历史版本仍可重判。恢复后执行 `rebuild-rankings`（1 条）与 `rebuild-contest-standings 1`（1 条），榜单 solved=1；对恢复库提交 1 发起受限批量重判成功创建 generation 2。
- [x] 管理重判任务、孤立文件清理和会话清理可重复执行。批量重判同键幂等重放不新增 run；`cleanup --dry-run` → 1/1/1，实跑 → 1/1/1，再次运行 → 0/0/0；`gc-test-data --dry-run` 可执行。
- [x] 测试集、日志、审计记录和备份保留期限明确。`AUDIT_RETENTION_DAYS=180`、`JUDGE_LOG_RETENTION_DAYS=30`、`SESSION_RETENTION_DAYS=30`、`ORPHAN_GRACE_HOURS=24`、`BACKUP_RETENTION_DAYS=14`，见 `.env.example` 与 `docs/OPERATIONS.md` §6。
- [x] 记录实际 RPO/RTO，解释与初始目标的差异。实测数据集（2 用户/1 题/1 测试集/1 比赛/1 提交）：备份 1s、恢复 1s（墙钟 2.7s）、榜单重建各 1.9s、恢复后 API 验证 0.34s；小数据集 RTO 约数秒，正式环境按数据体积估算；单机备份频率决定 RPO（建议每日 + 变更前）。

## A7R P6 审阅后补修

修订基线为 `de25635`。实施步骤与执行 Prompt 见 [P6_REMEDIATION_PLAN.md](P6_REMEDIATION_PLAN.md)。

A7R.1–A7R.6 保留 `06589c9` 的交付证据。独立复核新增三处收尾补修，见 A7R.7。

### A7R.1 备份一致性与逐文件校验

- [x] dump、迁移版本、计数和文件清单来自同一快照。备份与 GC 或内容变更有经同步点验证的互斥规则。`app/backup/create.py`：先取 `storage_write_lock`，在 `REPEATABLE READ READ ONLY` 事务中 `pg_export_snapshot()`，同一事务查询计数/迁移版本/测试集与测试点，`pg_dump --snapshot` 使用同一快照。`test_backup_uses_one_snapshot_and_verifies_each_file` 断言 manifest 计数等于备份前数据库计数、逐文件元数据等于数据库行与文件事实；`test_backup_blocks_gc_until_archive_is_published` 用 `OJ_BACKUP_TEST_SYNC_DIR` 同步点证明 GC 在锁内阻塞、备份归档含 GC 删除前的整套内容、释放后 GC 才删除行与目录；`test_concurrent_backups_with_same_stamp_keep_one_completed_dir` 验证并发/重用时间戳只留一个完成目录。
- [x] 每个测试点的输入及答案按数据库记录核对存在性、字节数、SHA256。合法零字节文件通过，缺文件或哈希错误拒绝。备份失败保护此前的完成目录。`tests/test_p6r_backup.py::test_backup_uses_one_snapshot_and_verifies_each_file` 含一个合法零字节答案；`test_backup_fails_on_missing_case_file_and_keeps_previous` 验证删除测试点后 exit 1、`stage=verify`、不生成完成目录、`.incomplete-*` 留痕、历史备份产物哈希仍一致。归档写完后重新逐成员核对集合/字节/哈希（`archive.verify_archive`）。内容目录去重（多套件共用 `storage_key`）按套件 ID 计数，`tests_unit/test_backup_manifest.py::test_verify_files_counts_shared_storage_key_per_suite` 覆盖。

### A7R.2 恢复与重试

- [x] 归档在隔离暂存区完成解包和逐文件验证。目录存在但测试点缺失、归档不可解包、查询失败均正常返回失败，目标库与数据目录可以安全重试。`restore.py` 顺序为 manifest → 隔离解包（拒绝绝对路径/`..`/链接/重复成员）→ 暂存库核对转储事实 → 空目标预检 → `pg_restore --single-transaction` → 同卷原子发布 → 复核。`test_restore_rejects_missing_case_files_then_retry_succeeds`、`test_restore_rejects_unpackable_archive_before_target`、`test_restore_rejects_file_hash_mismatch_before_target` 均在目标库 0 表、目标目录未创建时失败，随后同一目标用正常备份恢复成功；`test_restore_fails_when_target_database_missing` 验证预检查询失败非零退出并清理一次性校验库；`test_restore_resumes_after_database_and_publish_failures` 覆盖 `database` 前失败、`database_restored` 后失败与 `publish` 前失败的续跑。
- [x] 在独立目标实演一次坏备份失败再用正常备份恢复。记录阶段、退出码、目标状态与耗时。恢复后题目、比赛、提交和源码可读，榜单可重建，历史提交可发起同版本重判。2026-11-21 演练（隔离 PostgreSQL 17.6/Redis 7.4，3 用户/2 题/2 套件/4 测试点/1 比赛/3 提交）：坏备份 `stage=verify` exit 1（目标 0 表、无目录，3.22 s），同一目标换正常备份 exit 0（2.25 s）；恢复 3.29 s，榜单重建与源库 entries 逐字段一致，3 条源码一致，历史提交创建 generation 2 且 `problem_version_id` 相同。详见 `docs/OPERATIONS.md` §7.4 与 `test_restore_rebuilds_cache_and_rejudges`。

### A7R.3 凭据脱敏

- [x] 备份和恢复的连接、转储、查询和恢复失败只输出脱敏的阶段信息。用虚构凭据验证 stdout、stderr 和清单均不含密码或完整连接字符串。连接参数以 `-h/-p/-U/-d` 传递、密码仅走 `PGPASSWORD`；子进程输出经 `Redactor` 替换密码（含 URL 编码）与完整连接串；清单只保留 host/port/database。`test_scripts_do_not_leak_credentials` 用虚构凭据触发备份与恢复失败，断言 stdout/stderr 无密码、无用户名、无完整 URL 且保留 `stage=precheck`；`test_backup_uses_one_snapshot_and_verifies_each_file` 断言清单无 `oj:oj@` 与 `database_url`；`tests_unit/test_backup_manifest.py::test_pg_target_and_redactor_hide_credentials` 覆盖编码密码。

### A7R.4 批量重判幂等

- [x] 在真实 PostgreSQL／Redis 上，限额耗尽后同键同内容返回原 200、同键不同内容 409、新 key 429。并发同键只创建一份批次及其 run、outbox 和审计。服务端顺序改为幂等查询 → 事务锁复查 → 运行时上限 → 分钟限流。`test_batch_replay_precedes_rate_limit`（限流 1/分钟：重放 200 且响应相同、六表行数与 Redis 计数不变；异哈希 409；新 key 429 且无新行）与 `test_batch_concurrent_same_key_creates_one_batch`（两次 200、同一批次，仅 1 份 run/outbox/批次/批次项与 2 条审计）在 PostgreSQL 17.6 + Redis 7.4 通过。

### A7R.5 批量编号边界

- [x] 正 bigint 上限内的编号保持单项业务处理，越界、0、负值返回 422。有效与越界编号混合时无部分落库和限流消耗。通过后回填 A4。`_parse_submission_ids` 在任何业务查询、批次写入与 `enforce_rate_limit` 之前校验 `1..9223372036854775807`，0/负值/超限/非整数字段级 422。`test_batch_ids_out_of_bigint_range_rejected_before_writes` 覆盖 0、-1、`2^63`、超大数字、小数与非数字；混排请求整批 422，六表行数不变且限流键不存在；最大合法值返回单项 `NOT_FOUND`，已存在编号正常生成 generation 2。

### A7R.6 交付

- [x] 目标栈正常恢复、失败后重试、后端全量与静态门禁有实测记录。运维手册、API 契约与实施状态同步，P6-R 提交可回退，P7 等待独立复核。`pytest -q tests/test_p6r_backup.py tests/test_admin_ops.py` → 22 项通过（14 + 8），`tests_unit` 20 项通过；后端全量 `pytest -q tests tests_unit` → 321 passed、27 skipped，静态门禁全绿，详见 `IMPLEMENTATION_STATUS.md`。`OPERATIONS.md` §7、`API_CONTRACT.md` §1.7/§10.6、本文件与实施状态已同步；P6-R 提交以 `de25635` 为父，可回退。

### A7R.7 恢复状态与保留清理收尾

代码基线：R6–R8 为 `06589c9`，覆盖授权与 SHA256 边界为 `259c6b5`。实施步骤与执行 Prompt 见 [P6_REMEDIATION_FOLLOWUP.md](P6_REMEDIATION_FOLLOWUP.md)。

**修订前复现**（R6–R8 在 `06589c9` 工作树；边界两项在 `259c6b5`；隔离 PostgreSQL 17.6，真实备份）：

- R6：A 恢复后以 `publish` 故障停在 `database_restored`；B 以 `--force` + `database` 故障在写库前失败，旧实现把 `database_restored` 连同 B 的 `backup_id` 写进状态；B 普通重试 exit 0 且发布了 B 的文件，但目标库昵称仍是 A 的 `p6r_alice`。
- R7：恢复完成（数据库已提交）后把状态阶段改写为 `verified` 模拟 `database_restored` 未落盘；同一备份普通重试 exit 1，`目标库非空（22 张表）`。
- R8：基线 `prune_backups` 对过期、以数字开头、只有无关 `manifest.json` 的目录返回 `removed=1` 并删除。
- 覆盖续跑：A 恢复完成后，B 以 `--force` 在 `after_database_commit` 中断（数据库已是 B、目录仍是 A）；普通重试 exit 1 `目标测试数据目录非空`，再带 `--force` 会启动新尝试并重写数据库（标记 `attempt_id` 与 `restored_at` 均变化）。
- 坏清单清理：缺 SHA256 与非法 SHA256 的过期目录被删除；非 UTF-8 清单触发 `UnicodeDecodeError`，真实备份入口在发布新备份后以异常退出。
- 覆盖对象身份：在无本工具标记的目录上 `--force` 后于数据库提交时中断，移走原目录并放入顶层同名同大小的复制件（嵌套内容不同）；旧版顶层摘要完全相同，普通重试 exit 0 并把冒充目录改名为 `.replaced-*`，数据库标记未变。
- SHA256 严格性：把两个产物的 `sha256` 改成 64 位合法十六进制加尾随换行，`prune_backups` 仍视为有效归属并删除该过期目录（`re.match` 的 `$` 接受结尾换行）。

- [x] 恢复状态绑定备份、目标和恢复尝试。两份同计数、业务数据不同的备份交叉中断时，状态不串用。普通重试保护旧库，明确覆盖后查询实际数据确认新备份已恢复。状态 `state_version: 2` 绑定两个已验产物的 SHA256、`host:port/database` 与解析后的数据目录、随机尝试 UUID；只有三者匹配才继承阶段，`--force` 总是新尝试。`test_restore_state_isolated_between_attempts`：A（昵称 A）恢复完成，B（同计数/同测试文件、昵称 B）以 `--force` 在写库前失败后状态身份为 B、阶段 `verified`；B 普通重试被 `目标库非空` 拒绝且昵称仍为 A；再次 `--force` 后昵称为 B、标记尝试变更。`tests_unit/test_backup_manifest.py::test_state_identity_requires_attempt_and_both_artifacts` 覆盖仅归档变化、目标目录/数据库差异、无尝试身份与 v1 状态。
- [x] 数据库提交后、状态写入前中断时，同一备份可续跑并核对实际业务数据。不会重放已完成的数据库恢复，无关非空目标仍受保护。`pg_restore` 生成 SQL，`psql -1` 单事务执行并在末尾写入 `public.oj_restore_marker`（与恢复同一提交）。`test_restore_resumes_after_database_commit_without_state`：`after_database_commit` 故障后状态停在 `verified`、标记尝试与状态一致、目标目录未创建；普通重试输出 `resumed from stage=database_restored`，恢复标记 `restored_at` 未变化（未重复写库），业务计数与逐文件哈希通过。`test_restore_refuses_unrelated_non_empty_target` 验证无关非空库仍需 `--force`。
- [x] 目录改名后、状态写入前中断时，同一备份可续跑，已发布目录不重复改名或覆盖，文件字节和哈希一致。发布前把 `.oj-restore-attempt` 写入暂存目录并随原子改名进入目标；`test_restore_resumes_after_publish_without_state`：`after_publish` 故障后状态为 `database_restored`、目录标记尝试与状态一致；普通重试输出 `resumed from stage=files_published`，目录标记内容未变、没有 `.replaced-*`，业务计数与逐文件哈希通过。
- [x] 自动保留清理只选择归属可验证且到期的完成备份。当前、暂存、损坏、无关及链接重定向目录受保护，非正保留期不清理。`prune_backups` 只接受时间戳目录名 + 真实子目录 + v2 清单 + `tool.name=app.backup` + 目标标识 + 两个产物为普通文件且字节数一致，删除前排除符号链接/目录联接与 `keep`。`test_prune_only_removes_owned_expired_backups` 在同一临时根构造过期真实备份、当前备份、无关数字目录、损坏清单、缺产物、v1 目录与 `.incomplete-*`：只删除过期真实备份；当前备份过期也受保护；保留期 0/-1 不清理。`test_prune_skips_linked_expired_backup` 用目录联接（Windows）或符号链接（POSIX）验证不删除，平台不允许建链时跳过并记录原因。
- [x] `--force` 覆盖在数据库提交后中断时，普通重试能核实同一尝试的数据库标记与对原目录的覆盖授权，继续发布文件并保留旧目录；数据库标记与 `restored_at` 不变。状态新增 `overwrite_dir`（原目录身份：`st_dev` + `st_ino` 的目录对象标识），只在同一尝试内有效。`test_restore_forced_overwrite_resumes_after_database_commit`：A（昵称 A）恢复后，B（昵称 B）以 `--force` + `after_database_commit` 中断；状态 `verified` 且 `overwrite_dir` 与 A 目录对象身份一致，数据库昵称为 B、标记为 B；普通重试 exit 0、`resumed from stage=database_restored`，标记 `attempt_id`/`restored_at` 不变，昵称为 B，旧目录以 A 的标记保留为 `.replaced-*`，逐文件哈希通过。`test_restore_forced_overwrite_resume_rejects_changed_directory`：目录被换成无关目录后普通重试仍拒绝，无关目录与数据库标记均未改变。上一轮“B 在提交前失败、普通重试保护 A”的 `test_restore_state_isolated_between_attempts` 保持通过。
- [x] 覆盖授权绑定实际目录对象。`--force` 首次登记 `overwrite_dir = {kind: "fs-object", device, inode}`（`st_dev` + `st_ino`，Windows 为卷序列号与文件索引）；续跑同时核对同一尝试的数据库标记与当前目录身份，`_publish_dir` 在改名前再次核对。旧版 `tree:`/`attempt:` 字符串摘要、结构不符、读取失败或不提供稳定 `st_dev`/`st_ino` 的环境都不授权自动替换；首次 `--force` 无法登记身份时直接拒绝并提示手工移走目录。`test_restore_forced_overwrite_resume_rejects_imposter_directory`：在无标记外部目录（顶层 `alpha.bin`/`beta.bin`）上以 `--force` 恢复 B 并在 `after_database_commit` 中断；把原目录整体移走并放入无标记复制件（顶层文件同名同大小，`alpha.bin` 内容不同），普通重试 exit 1（`目标测试数据目录与原覆盖授权不符`），冒充目录与被移走目录的逐文件字节/SHA256 均未变、无 `.replaced-*`，数据库标记与昵称不变。`tests_unit/test_backup_manifest.py::test_dir_object_identity_is_bound_to_the_directory_object` 覆盖复制件、旧版字符串摘要、缺字段/类型不符与符号链接。
- [x] 清单 SHA256 严格校验。`load_manifest` 与 `verify_product_file` 要求 `sha256` 字段本身是字符串，并用 `fullmatch` 完整匹配 64 位小写十六进制；尾随换行、大写、长度不符与非字符串一律判为无效。`test_backup_entry_keeps_trailing_newline_sha_manifest` 在同一临时根放入正常过期备份与「64 位合法十六进制 + 尾随换行」清单目录，执行真实 `backup.sh`：新备份 exit 0、输出 `pruned 1 expired backup(s)`，只删除正常过期备份，尾随换行目录保留。`tests_unit/test_backup_manifest.py::test_manifest_sha256_requires_strict_lowercase_hex` 覆盖合法值、大写、63/65 位、非十六进制、整数、列表、`None` 与布尔值。
- [x] 自动保留清理遇到缺少/非法 SHA256 或非 UTF-8 清单时跳过该目录，且不影响已经发布的新备份命令。清理复用 `load_manifest` 的结构校验（格式版本、产物条目、SHA256 格式、字节数），保留目录归属、普通文件、产物大小与保留期检查；`load_manifest` 把 `UnicodeDecodeError` 归为解析失败。`test_backup_entry_skips_bad_manifests_when_pruning` 在同一临时根放入过期完整备份、缺 SHA256、非法 SHA256 与非 UTF-8 清单，执行真实 `backup.sh`：新备份 exit 0 并输出 `pruned 1 expired backup(s)`，只删除过期完整备份，三个坏清单目录保留。`tests_unit/test_backup_manifest.py::test_manifest_rejects_non_utf8_bytes` 覆盖解析失败。
- [x] 真实 PostgreSQL 定向回归、后端全量和静态门禁有实测记录，`docs/OPERATIONS.md` §7 和实施状态已更新，提交可回退。定向、全量与静态结果见 `IMPLEMENTATION_STATUS.md`；`OPERATIONS.md` §7.1/§7.2/§7.2.1/§7.4/§7.5 已同步状态身份、断点、标记边界、`--force` 与保留策略。

**独立复核通过（`b88e50e`）**。隔离 PostgreSQL 17.11、Redis 7.4.12 下复跑 P6 定向 33 项，后端纯逻辑 33 项通过。正常续跑、目录对象替换拒绝与坏清单保留均有实测证据。详见 [实施状态](IMPLEMENTATION_STATUS.md#p6-r-独立复核通过2026-11-21)。

## A8 联调与性能

**P7 实测（2026-11-21，代码基线 `b88e50e`）**：完整记录见 [DELIVERY_REPORT.md](DELIVERY_REPORT.md)。环境为 Windows 10 + 本机独立 PostgreSQL 17.6 / Redis 7.4；WSL2/Docker 被安全策略拦截，go-judge 与 Nginx 未运行。

**P7-R 目标环境复验（2026-11-21，代码基线 `1f43f55`）**：WSL2 Ubuntu 24.04 + Docker Engine 29.9.3 / Compose v5.7.0，PostgreSQL 17.11、Redis 7.4.12、go-judge v1.14.0，生产镜像 `fastapi-oj-backend:p7r` / `fastapi-oj-frontend:p7r`。R1–R4、真实判题、浏览器闭环、备份恢复与压测结果见 [DELIVERY_REPORT.md](DELIVERY_REPORT.md) §11；历史 Windows/Vite 结果按环境保留。

### A8.1 最终闭环

- [x] 从干净仓库和空数据库按部署文档启动全部必要服务。**目标栈实测（A8.4）**：WSL2 Linux Docker 空卷执行 `docker compose config --quiet`、`up -d --build`，`migrate` 完成 5 个迁移后退出 0，backend healthy，Dispatcher/Worker/Nginx 随后启动；同源 `/api/v1/problems` 200。Windows 本地历史记录保留：空库 `oj_p7` 执行 5 个迁移、`seed-demo`、创建管理员与用户，`python -m app` 启动后 `live/ready` 均为 200。
- [x] 真实域名或本地同源入口下完成账号、刷题、比赛和管理操作。**目标栈（A8.4）**：真实 Nginx + Chromium 完成 r3b1 登录、练习 AC（#1）、比赛报名与提交 AC（#2）、详情与比赛榜；admin 登录、建题/上传/发布、`/admin/ops` 重判 generation 2 AC。历史 Windows 记录：生产构建经 `vite preview` 同源入口完成 alice 报名/比赛提交/榜单、admin 重判/建题/上传/发布。
- [x] 数据库升级和应用重启保留已有数据与任务恢复能力。已有数据上 `alembic upgrade head` 为 no-op；API 多次重启后计数与业务行不变；停止 Worker 后提交 3 条（QUEUED），清空 broker 后重启 Worker，24.77 s 内全部 `FINISHED`（无沙箱环境为 `SE`，3 次尝试）。
- [x] 后端检查、数据库集成测试、前端类型检查、构建和浏览器 E2E 通过。**P7-R 目标栈**：WSL2 Linux venv `pytest -q tests tests_unit` → **326 passed、51 skipped，81.86 s**（skip：27 真实沙箱 + 24 需 PostgreSQL 客户端的备份脚本用例；真实沙箱另跑 25 passed、Worker 2 passed；备份/恢复在目标容器实测）。Ruff/格式（108 文件）/mypy（74 源文件）/`uv lock --check` 通过；`pnpm test` 56 passed、`pnpm type-check`、`pnpm build` 通过；Nginx + Chromium E2E 见交付报告 §11.6。历史 Windows：345 passed、27 skipped，596.81 s。
- [x] 真实沙箱测试与故障注入报告包含实际版本和命令。**目标栈实测**：go-judge v1.14.0（Go 1.27.3，`fastapi-oj-judge:1.14.0`，镜像 `b74dbb187e25`）；`OJ_REAL_JUDGE=1 pytest -q tests/test_judge_real.py` → 25 passed（36.49 s），`tests/test_p5_worker.py` → 2 passed（5.53 s）。Worker 强停后 76 s attempt=2 AC；broker 清空后 69 s 全部 AC；600 条积压 145 s 全部 AC。详见交付报告 §11。
- [x] 已知限制、待验收项与上线阻断问题清楚记录。P7-R 已在目标栈消除真实沙箱、Nginx、生产镜像构建、超载突发与真实判题吞吐阻断；剩余限制为 100 并发 p95、HTTPS `Secure` Cookie、多 worker 容量与仓库镜像 digest，见 `DELIVERY_REPORT.md` §11.10。历史 Windows 阻断记录保留在 §8。

### A8.2 压测方法

将 API 与评测容量分别测量，报告测试机器、服务分布、执行槽、数据量和题目资源限制。P7-R 目标栈：WSL2 Ubuntu 24.04 / 16 vCPU / 1.9 GiB，PostgreSQL 17.11 + Redis 7.4.12 + go-judge v1.14.0，API 单进程，Worker 并发 2，go-judge parallelism 2；127 用户、1,003 题、10,627 条提交、1 场比赛。历史 P7 数据规模：100 用户、1,003 题、10,004 条提交、1 场比赛；API 单进程，Worker 并发 1，go-judge 未运行。

- [x] 生成至少 1,000 道题目元数据、10,000 条提交记录和百名用户用于查询测试。1,000 道压测题（3 难度循环）、10,000 条提交（70% AC / 20% WA / 10% TLE，绑定版本与语言）、100 名用户，均写入真实 PostgreSQL。
- [x] 100 个虚拟用户浏览题库、个人页和比赛榜，混合进行认证读取。100 个会话（账号轮换）30 s 发出 5,859 次请求，全部 200；p50 412.2 ms、p95 929.6 ms、p99 1,322.2 ms，约 195 req/s。同一负载下 50 并发 p95 377.6 ms 达标；100 并发未达 500 ms 目标，作为容量约束记录。
- [x] 以 20 次提交/秒持续 30 秒测试受理与排队，用户分布满足实际限流约束。**目标栈实测（默认限额，Worker 暂停）**：120 个账号 × 5 次、每账号间隔 6 s、起始错开 0.05 s；29.99 s 内 600 × 202，实际 20.01 次/秒，0 × 429、0 × 5xx；每次独立幂等键。数据库新增 submission/初代 run/outbox 各 600，600 个 QUEUED，Celery 队列 600。恢复 Worker 后 145 s 全部 FINISHED/AC；排队 p50 110.5 s / p95 157.2 s，执行 p50 0.456 s / p95 0.523 s。详见交付报告 §11.7。
- [x] 使用真实轻量题和较重题分别测量判题吞吐与排队延迟。**目标栈实测**：轻量 A+B 600 条全部 AC，吞吐约 4.1 条/s，排队 p50 110.5 s / p95 157.2 s，执行 p50 0.456 s / p95 0.523 s；较重程序 20 条全部 AC，排队 avg 3.14 s / max 6.0 s，执行 avg 0.611 s / p95 0.649 s；SE 0。详见交付报告 §11.7。
- [x] 在持续判题时查询排行榜，观察 API 延迟、连接池与锁等待。**目标栈实测**：600 条真实判题进行中同时 50 并发混合读取（含练习榜与比赛榜）30 s，4,777 请求全部 200，p50 318.0 ms、p95 **483.8 ms**、p99 616.6 ms、159.2 req/s；PostgreSQL 连接峰值 12、Lock 等待 0。详见交付报告 §11.7。
- [x] 测试缓存失效后的排行榜重建开销。清空 Redis DB0 后练习榜冷读 38.7 ms、缓存命中 3.3 ms；`rebuild-rankings` 99 条 1.71 s，`rebuild-contest-standings 1` 1 条 1.62 s。
- [x] 测试超载时的限流和积压恢复，记录恢复到正常延迟的时间。**目标栈实测**：同账号连续提交首个 202、其后 9 × 429（`Retry-After: 2`），2.1 s 后恢复 202；200 并发读取 10 s（p95 6,468.7 ms，全部 200）后，50 并发两个 10 s 窗口 p95 分别为 675.1 ms、676.1 ms；Worker/broker 恢复见 A8.4 与交付报告 §11.7。
- [x] 首轮压测暴露并修复连接池耗尽（默认 5+10，100 并发 30 s 超时、1 个 500）与提交列表 N+1（20 行约 74 ms → 29 ms）；连接池改为 `DB_POOL_SIZE`/`DB_MAX_OVERFLOW`/`DB_POOL_TIMEOUT_SECONDS` 可配置。

建议目标为普通读取与提交受理 p95 小于 500 ms、受理请求中的非预期 5xx 小于 1%，判题完成时间按排队与执行分别报告。本轮提交受理 p95 21.2 ms、5xx 0%；读取 50 并发 p95 377.6 ms 达标，100 并发 929.6 ms 未达标。队列允许受控积压，全部已受理任务最终可追踪并得到结果；真实判题无法在此环境验证。

### A8.3 交付报告模板

`docs/DELIVERY_REPORT.md` 已按下列模板记录：验收日期、源码提交号、依赖版本与锁文件、Linux/cgroup/go-judge/编译器版本、镜像 ID、硬件与服务拓扑、数据规模、执行槽、命令与结果、API p50/p95/p99、受理成功率、判题吞吐与排队/执行耗时、SE 与重试、故障注入、备份恢复、通过项、待验项与阻断项。P7 历史的“镜像未构建/判题未测得”记录保留在 §1–§10；P7-R 目标栈结果见 §11。

### A8.4 P7-R 生产入口与目标环境复验

代码基线为 `1f43f55`，见 [P7-R 方案及 Prompt](P7_REMEDIATION_PLAN.md)。

- [x] R1。真实 Nginx 通过配置检查。比赛、提交、榜单和个人页可直接打开与刷新，API、静态资源和未知路径按预期分流。生产镜像 `nginx -t` 通过；19 条 SPA 路由 200，`/api/v1/problems` 200，未知路径、缺失资源、私有测试数据与 `%2f` 编码穿越探测 404。详见交付报告 §11.2。
- [x] R2。空卷迁移成功后才放行业务服务，迁移失败阻断入口。旧库升级和应用重启保留数据与待判任务。空卷 5 个迁移后 API 可用；故障覆盖使 migrate Exited(1)，backend/worker/dispatcher/nginx 均 not started；修复后重试成功；`oj_upgrade` 0004→0005 保留 1 用户/题/提交/QUEUED run/outbox；`down`（保留卷）后重启数据保留。详见 §11.3。
- [x] R3。经 Nginx 的不同来源各用独立登录/注册 IP 配额。实测同来源触发 429 与 `Retry-After`，客户端自带转发头无法改写限流身份。A 第 6 次注册 429（`Retry-After: 3419`），B 注册/登录正常；A 第 11 次登录 429（`Retry-After: 60`），旋转 `X-Forwarded-For` 无效；生产 `FORWARDED_ALLOW_IPS=172.28.0.10`。详见 §11.4。
- [x] R4。`deploy/.env.prod` 被 Git 忽略、样例可追踪。生产上下文排除本机依赖、环境和数据文件，生产镜像实际构建成功。`git check-ignore -v --no-index` 命中 `.gitignore:19`；构建上下文仅 615.50/516.60 kB（本地 `node_modules` 存在）；镜像内按锁文件安装。构建暴露并修复缺失 `packaging` 与 `postgresql-client`。详见 §11.5。
- [x] 目标环境已有镜像与版本记录。Nginx 浏览器闭环取得真实评测及重判结果，权限与 Cookie 检查、Worker 恢复和备份恢复有可复验记录。WSL2 Linux Docker、PostgreSQL 17.11、Redis 7.4.12、go-judge v1.14.0；浏览器练习 AC（#1）、比赛 AC（#2）、管理建题/上传/发布/`/admin/ops` 重判 generation 2 AC；Cookie HttpOnly/SameSite=Lax、CSRF 403、越权 404；Worker 强停 76 s AC（attempt 2）、broker 清空 69 s AC；备份 0.25 s / 恢复 0.71 s / 恢复库重判 generation 3 AC。详见 §11.6、§11.8。
- [x] 核对受理压测配置与实际新增三表行数，复测 50/100 并发读取、真实判题吞吐/排队、持续判题查榜及超载恢复。交付报告包含实测命令、结果、阻断和容量限制。默认限额 120×5：600 × 202、三表各 +600、600 QUEUED、145 s 全部 AC；50 并发 p95 540.4 ms、100 并发 p95 1,443.6 ms（未达 500 ms，记录容量）、持续判题 50 并发 p95 483.8 ms；200 并发过载后 50 并发 p95 675 ms。详见 §11.7、§11.10。

### A8.5 P7-R 部署收尾

代码基线为 `93f05ce`，见 [部署收尾方案与执行 Prompt](P7_REMEDIATION_FOLLOWUP.md)。既有 A8.4 证据按运行环境保留。

- [x] R5。恢复测试数据写入持久卷，API 和 Worker 容器重建后仍能读取恢复数据。通过正式部署配置发起一条历史重判，真实 Worker 发布新 generation 的 AC。备份恢复到 `/data/testdata/restored`（0.77 s，127 用户/1003 题/10627 提交），测试点字节与 SHA256 与恢复库一致；API/Worker 容器 ID 由 `14a890…/071d6d…` 变为 `e6417d…/a8a365…`，API 读写、Worker 只读；经 Nginx 重判提交 #1，generation 3 的 `current_run` 与 `effective_run` 均为 AC。详见交付报告 §12.1。
- [x] R6。虚构 PostgreSQL 密码含 `@` 和 `%` 时，隔离栈迁移、API、真实判题和备份连接均能工作，显式 `DATABASE_URL` 用法兼容。应用用 `URL.create` 编码组件构造连接串，Alembic 用 `%%` 转义；隔离库 0001→0005 迁移成功、API ready 200、Worker 真实 AC、备份 0.22 s；显式编码 URL 连接返回 `current_database()=oj`。详见 §12.2。
- [x] R7。用虚构环境文件验证 Docker 排除规则，生产镜像按冻结锁文件构建，生产配置样例仍可追踪。`.dockerignore` 覆盖任意层级 `.env`/`.env.*`；虚构 `frontend/.env.production` 与 `.env.staging` 构建探针返回 `CopyIgnoredFile` 与 `not found`；上下文 616.89/516.64 kB，前后端镜像按锁文件构建成功；`deploy/.env.prod.example` 仍由 Git 跟踪。详见 §12.3。
- [x] 相关回归与定向验证有实测记录，README 和交付报告包含恢复、切换与回退命令，保留可回退提交。目标定向 92 passed（14.98 s）；全量后端 **329 passed、51 skipped，85.53 s**（skip 为 27 真实沙箱 + 24 需 PostgreSQL 客户端的备份脚本用例）；Ruff、格式 109 文件、mypy 74 源文件、`uv lock --check` 通过；README、部署样例、A8.5、交付报告与实施状态已更新。详见 §12.4。

**定向独立验收通过（`03d7c14`）**。实际复核 API/Worker 的恢复库与持久卷、6 个文件哈希、只读新容器可见性、generation 3 AC、保留字符凭据与 Docker 环境文件排除。发版前完整验证待执行。见 [交付报告](DELIVERY_REPORT.md#125-定向独立验收)。

### A8.6 Windows 原生判题适配

代码基线为 `03d7c14`。复用既有 `GoJudgeClient`、outbox/Dispatcher/Worker 与判题状态机，平台差异集中在 `backend/app/judge/execution.py`。

- [x] 编译命令、工作路径、环境变量、产物名、输出收集与平台输出限制集中到 Linux/Windows 两套配置，由 `OJ_JUDGE_PLATFORM` 或 `sys.platform` 选择；未知语言回退数据库 `language_profiles`。新增 `tests_unit/test_judge_execution.py` 覆盖两套配置、回退与覆盖选择。
- [x] Windows 原生 go-judge 跑通 Python 提交 → Worker → 判题结果：API 202 → outbox → Dispatcher → Celery → 独立 Worker → Windows go-judge，python-ac **AC**、attempt 1、31 ms。见交付报告 §13.2。
- [x] 接入 C++17：MinGW `g++.exe` 15.2.0 编译 `main.exe`，相对路径运行，cpp-ac **AC**、attempt 1、16 ms。
- [x] 核对编译错误、超时与输出收集：python-ce 返回 **CE** 且 `SyntaxError` 编译日志落库；python-tle 在 1000 ms CPU 上限下 **TLE**（实测 1,031 ms）；stdout/stderr 由 `files` 收集，`files.max` 超限探针返回 **OLE**。见 §13.2。
- [x] Linux 现有镜像回归冒烟：强制 Linux 配置后，`test_real_compile_once_and_cache_cleanup` **1 passed，2.43 s**（C++ AC 编译一次、两点复用、缓存清理），Python AC **1 passed，1.79 s**；判题容器 `/version` 为 `os=linux`、`v1.14.0`。见 §13.3。
- [x] 回归与交付记录：`tests_unit` 45 passed；判题/Worker 定向 `test_judge_units.py`、`test_judge_budget.py`、`test_p5_worker.py` **37 passed、1 skipped**；Ruff、`ruff format --check`、mypy 通过；README 记录两种启动方式，交付报告与实施状态已更新；保留可回退提交。Windows 无 cgroup/ulimit，隔离强度弱于 Linux，只用于开发/本机验收。
- [ ] 完整 E2E、压测与故障演练按计划留到发版候选版本统一执行；Windows 侧 MLE/RE 的 Worker 集成用例未纳入本批。

> A8.6 保留原始交付记录；其中 Windows 的 `files` 文本收集已在 A8.7 改为 `copyOutCached` 原始字节通道。

### A8.7 Windows 判题兼容补修

代码基线为 `6f63166`，见 [兼容补修方案与执行 Prompt](WINDOWS_JUDGE_REMEDIATION_PLAN.md)。A8.6 保留本批原始实测记录。

- [x] 平台选择由 Settings 统一读取 `.env` 与进程环境。Windows Worker 默认连接 Linux 沙箱可 AC，原生 Windows 可显式启用，工具链路径配置有效。新增 `oj_judge_platform`（默认 `linux`）、`oj_windows_gpp`、`oj_windows_python`；单测覆盖默认值、仅 `.env`、进程环境覆盖与工具路径。Windows Worker 未设平台时经真实 Linux 沙箱 **AC（5.25 s）**；临时 `backend/.env` 驱动 Windows 原始字节测试通过（8.21 s），进程环境覆盖 `.env` 实测返回 `linux`。
- [x] Linux 执行旧提交时使用绑定的旧语言配置。Linux 不再按 `language_key` 覆盖命令，源码名、产物名、编译与运行参数全部来自 `language_profile_id`。单测用同一 `cpp17` 键的两份不同命令核对 Worker 实际请求的源码名、编译参数、`copyOutCached` 产物与运行落位；真实 Linux 冒烟 **2 passed，2.61 s**（C++ 编译一次/两点复用/缓存清理，Python AC）。详见交付报告 §14.2。
- [x] 真实 Windows 节点使用原始字节比较。运行阶段由 `cmd /d /s /c` 重定向到任务临时文件，`copyOutCached` + `/file/{id}` 下载原始 bytes；exact 用例：`ff` vs `ff` **AC**、`fe` vs `ff` **WA**、1024 字节 `ff` 恰好等于上限 **AC**、1025 字节 **OLE**、空输出对空答案 **AC**。真实 Worker 测试 **2 passed，15.22 s**，结束后 go-judge `list_files()` 为空。详见 §14.3。
- [x] 相关回归和静态检查有实测记录，README、配置样例、交付报告及实施状态同步，有可回退提交。`tests_unit` **48 passed**；判题/Worker 定向 **37 passed、1 skipped**；Ruff、`ruff format --check`、mypy 通过。

### A8.8 Windows 执行边界补修

代码基线为 `0d1853c`，见 [补修方案与执行 Prompt](WINDOWS_JUDGE_FOLLOWUP.md)。

- [x] `OJ_WINDOWS_PYTHON` 指向含空格的路径，真实 Windows Worker 使用该解释器经 go-judge v1.14.0 完成提交，最终 `FINISHED/AC`。原因是 `cmd /S` 会剥掉命令首尾引号；Windows 运行前缀改为 `cmd /d /c`。真实路径 `C:\Temp\oj judge space\vpy\Scripts\python.exe` 经 Worker 得到 **AC**（31 ms，attempt 1）；`test_judge_windows.py` 全量 **3 passed，20.34 s**，Python/C++、原始字节、空输出、OLE 与缓存清理均通过。详见交付报告 §15.1。
- [x] Windows 运行时只下载 stdout。测试替身验证正确 stdout 仍获 AC，stderr 下载未调用，输入、stdout 与 stderr 缓存均尝试删除。新增 `test_windows_downloads_only_stdout_and_deletes_stderr_cache`，断言下载列表仅 `out-1`，删除集合为 `err-1`、`input-1`、`out-1`。详见 §15.2。
- [x] 相关回归与静态检查有实测记录，Linux 共用路径冒烟通过，文档同步并有可回退提交。`tests_unit` **49 passed**；判题/Worker 定向 **37 passed、1 skipped**；真实 Linux AC 冒烟 **1 passed，2.06 s**；Ruff、`ruff format --check`、mypy 通过。

**独立复核通过（`db1b216`）**。独立启动原生 Windows go-judge v1.14.0，`tests/test_judge_windows.py` **3 passed，20.35 s**。`tests_unit` **49 passed**（含 stderr 下载/清理回归），判题/Worker 定向 **37 passed、1 skipped**，Ruff、格式检查、mypy 通过。跳过项为真实 Linux Worker 集成用例，本轮沿用交付报告 §15.3 的 Linux AC 冒烟证据。

### A8.9 首个发版候选

候选代码基线 `d398937`，见 [发版候选方案与 Prompt](RELEASE_CANDIDATE_PLAN.md)。

- [x] 生产形态空库启动与单迁移通过，锁文件、镜像标识、后端全量及前端构建结果有记录。WSL2 生产 Compose 项目 `oj-rc` 空库启动，`oj-rc-migrate-1` 退出码 0，HTTP/HTTPS `live/ready` 200；候选 `d398937`、`uv.lock`/`pnpm-lock.yaml` SHA256、六个镜像 ID/digest 已记录。后端全量 **344 passed / 56 skipped**，真实判题 **28 passed**，备份用例 **25 passed**，Ruff/格式/mypy/`uv lock --check` 通过；前端冻结锁文件安装、**101 passed**、类型检查与生产构建通过。详见交付报告 A8.9 §1–§2。
- [x] 实测真实 Linux go-judge 与 Worker；Windows 开发模式实测或待验单独注明。go-judge v1.14.0（privileged、cgroupns=host、parallelism=2，g++ 13.3.0 / Python 3.12.3）下 `OJ_REAL_JUDGE=1` 跑 `tests/test_judge_real.py tests/test_p5_worker.py` **28 passed，45.12 s**；C++/Python 判定与 Worker 连续任务均通过。Windows 原生本轮未在 Linux 候选栈重跑，沿用 A8R 的 3 passed 证据，MLE/RE 仍待验证。详见 §2–§3。
- [x] 真实 Nginx 同源 HTTPS、会话 Cookie/CSRF、权限边界及用户和管理员浏览器闭环通过。`tls` nginx（1.27-alpine，18443）→ nginx → backend；`oj_session` 为 `HttpOnly; SameSite=Lax; Secure`，缺 CSRF 403 `CSRF_TOKEN_MISSING`、错令牌 403 `CSRF_TOKEN_INVALID`，登录限流 429 且伪造 XFF 无效。浏览器走通管理员选题/排序/保存/发布/重开、批量重判与开赛锁定 409、账号禁用启用与一次性密码恢复；用户注册/练习 AC/状态与练习榜、比赛报名/私有题 AC/比赛榜；匿名私有题与他人源码均 404。截图见 `docs/rc-evidence/`，详见 §4。
- [x] 记录 50/100 并发读取、20 次/秒提交、排队和执行、持续判题查榜结果与容量结论。50 并发 **182.9 rps、p95 448.4 ms**（达标、0 错误）；100 并发 **p95 1,112.9 ms**（未达 500 ms，单 API 进程 CPU 约 95% 为瓶颈）。20 次/秒提交 600 次尝试、480 受理且全部 AC、0 SE、attempts 均 1；等待 p95 40.98 s、执行 p95 0.29 s；持续判题时榜单 6.3–18.6 ms。初测详见 §5；容量复测见下节。
- [x] 实测任务故障恢复、备份切换与重建后的历史重判，记录耗时与回退路径。判题中强杀 Worker 后 attempts=2、约 77 s 终态 TLE；broker 丢失后约 60 s 重投、67 s 终态 AC；judge 重启后提交 1 s 内 AC。备份 0.26 s、恢复 0.76 s 到空库与卷内新目录，计数与逐文件 SHA256 一致，重建榜单后新 API/Worker 对历史比赛提交重判 generation 3 AC 且仍绑定私有题 v1。回退镜像标签与备份路径见 §6–§7。
- [x] 交付报告绑定候选提交，逐项标明通过、跳过、失败与上线阻断。交付报告新增 A8.9 章节与容量复测节，绑定 `d398937`、环境、镜像、命令、通过/跳过项、容量与恢复数据、已知限制及回退路径。结论：候选范围无上线阻断缺陷；容量复测确认 2 API 在 50 并发空闲读取下达标（p95 360–441 ms），100 并发（p95 1,108 ms）和 50 并发 + 20 次/秒混合写入（p95 575 ms）未达标，建议按 2 API、50 并发先行并继续扩容复测。

#### A8.9 容量复测

已核对候选代码与两份锁文件。按 [容量复测 Prompt](RELEASE_CANDIDATE_PLAN.md#6-a89-容量复测-prompt) 验证以下容量结论。

- [x] 在默认账号限额下复测 20 次/秒受理。区分尝试和实际受理速率，按本轮数据核对提交、run 与 outbox。120 账号各 5 次、间隔约 6 秒，起始待判 0；600 次尝试 **600/600 受理（202）**，无 429/4xx/5xx，受理 p95 32.3 ms，首末受理 29.91 s、**20.06 次/秒**；终态 600/600 AC、0 SE、generation=1、attempts=1、单提交单 run，outbox 600 条无重复，等待 p95 55.18 s、执行 p95 0.29 s。上一轮 480/600 的 120 次 429 为 60 账号 3 秒间隔触发限流，本轮未放宽限额。详见交付报告 A8.9 容量复测 §1。
- [x] 按拟上线的读取负载在持续判题时实测。若目标为 100 并发，单进程与多进程对照记录实际 p95；50 并发已记录的仅为本轮单进程读取窗口。固定 2 个客户端进程与同一 TLS 入口：1 API 50/100 并发 p95 **548.9–674.1/1,313.7 ms**；2 API（各 10+10 连接）p95 **360.0–441.1/1,108.4 ms**，50 并发达标、100 并发未达；50 并发 + 20 次/秒持续判题混合窗口读 p95 **574.8 ms**、PG CPU 127–150%，提交 600/600 受理且全部 AC。资源、连接预算与客户端对照见交付报告容量复测 §2–§3。

## A9 高优先级回归集合

每次改动认证、版本、判题状态或比赛计分时，优先回归以下行为。

1. 提交幂等与原子受理。
2. 旧 attempt、旧 generation 发布保护。
3. 正常退出且错误输出返回 WA。
4. 隐藏测试数据与他人源码权限。
5. 私有比赛题赛前访问限制。
6. 比赛截止时间左闭右开。
7. CE/SE 罚时口径与首次 AC。
8. 重判导致 AC 前移、后移与消失。
9. 练习通过题数去重及榜单重建。
10. Worker 与沙箱重启后的恢复。

## A10 账号管理与密码恢复

代码基线为 `db1b216`，见 [实施方案与 Prompt](ACCOUNT_MANAGEMENT_PLAN.md)。

- [x] 管理员可搜索、分页、启用和禁用账号。禁用撤销既有会话，普通用户看不到管理入口，直接访问管理 API 为 404。新增 `/admin/users`、管理员导航与 `requiresAuth/requiresAdmin` 守卫；列表展示用户名、昵称、角色、状态、注册时间，搜索/清空回第一页，列表请求序号保证最新响应生效。禁用确认显示目标与“所有会话失效”，当前管理员行隐藏禁用；写请求走 `authStore.write`，同行提交防重复。浏览器实测禁用后用户旧会话被重定向登录，启用后旧密码可重新登录；普通用户无入口且直开被送回首页。后端 `tests/test_admin_accounts.py tests/test_p1_remediation.py` **20 passed，5.79 s**。详见交付报告 §16.1、§16.4。
- [x] 令牌仅在当次管理弹窗展示，可复制，离开后清除，迟到响应无法恢复旧令牌。匿名重置使用现有 CSRF，一次性凭据成功后撤销旧会话。新密码可登录，已用凭据不可复用。凭据仅保存在当前组件引用；关闭、离页、卸载或会话失效时递增序号并清空，浏览器实测关闭后页面不含 token，URL 与浏览器存储不含凭据。用户重置走 `/reset-password` + `authStore.write`，204 后清空表单、CSRF 与用户态；422 显示“重置凭据无效或已过期”。浏览器实测旧会话失效、旧密码失败、新密码成功、重放 422。前端 Vitest 覆盖迟到响应、会话失效清除、422 与 204 清理。详见 §16.2。
- [x] `/admin/users` 与 `/reset-password` 可经同源入口直开和刷新。既有 Nginx 路由边界保持，账号定向测试、前端测试和构建有实测记录。`/reset-password` 加入有限 SPA 前缀；真实 Nginx 1.27-alpine `nginx -t` 通过，两个新增 URL 直开/刷新 200、未知静态路径 404。`test_deploy_entrypoints.py` **5 passed**；`pnpm test` **65 passed**、`pnpm type-check` 与 `pnpm build` 通过。详见 §16.3。
- [x] 一次同源浏览器走查覆盖管理员发放与用户重置，README、实施状态和实际证据同步，保留可回退提交。Playwright 三个独立上下文走通搜索/禁用/启用、旧会话失效、凭据展示与清除、匿名重置、旧会话再次失效、新旧密码切换、凭据重放 422、普通用户守卫与刷新/404；结果 **PASS**。脱敏截图见 §16.4。

### A10R 独立复核补修

复核 `8a135d1`。既有 Vitest 65 项、类型检查及账号与部署回归 25 项通过。三项临时定向用例在当前提交复现，见 [补修 Prompt](ACCOUNT_MANAGEMENT_PLAN.md#6-a10-定向补修-prompt)。

- [x] 首次打开或刷新账号页自动请求第一页，无需先点搜索。`AdminUsersView` 挂载时调用 `load()`；新增组件级用例直接挂载并断言 `listAdminUsers` 调用 1 次、展示账号；失败首屏展示重试入口，重试后显示列表。修复前该用例断言调用 0 次而失败。`pnpm test` **13 files / 70 passed**。详见交付报告 §17.1。
- [x] 管理页离开或管理员会话变化后，待确认或待 CSRF 的操作不会发写请求，已发出请求的迟到响应不会展示凭据。新增生命周期序号与 `deactivate()`：离页、卸载、登录态或管理员 ID/角色变化时递增序号并清空待处理操作；确认后、`authStore.write` 回调真正调用 API 前再次校验，响应返回后再次校验。新增“确认等待离页不写”“已发出后离页不更新”用例；修复前分别因缺少 `deactivate` 失败。浏览器实测确认框打开后离页，账号仍为 `active`。详见 §17.2。
- [x] 启用或禁用成功后，晚到的旧列表不会回退已确认的账号状态。写成功时递增列表请求序号并停止旧 loading，随后局部更新状态；新增“旧列表 Promise 后到”用例，修复前状态从 `disabled` 回退为 `active`，修复后保持 `disabled`。详见 §17.3。
- [x] 分页与写操作后的刷新一致。写成功改为按已提交的搜索词与当前页码重新读取，不再直接丢弃读取；新增“第 1 页禁用挂起 → 第 2 页 GET → POST 先完成 → 旧 GET 后到”用例，修复前页码为 2 却仍显示第 1 页账号（`bob`），修复后显示第 2 页账号（`page2-user`），未提交的搜索词不参与刷新，旧 GET 不能覆盖。详见交付报告 §18.1。
- [x] 导航失败时恢复仍挂载的账号页。使用真实 Vue Router 内存历史与懒加载抛错路由，`onError`/`afterEach` 失败时只恢复新操作，不恢复已作废请求或凭据；修复前搜索请求仍停在 1 次，修复后可重新搜索并发起新的禁用写请求；成功离页后不恢复。详见 §18.2。
- [x] `deactivate()` 作废在途列表读取。离页时递增列表请求序号并停止 loading；恢复后旧 GET 无论成功或失败都不能更新列表、总数、错误或 loading，之后再次搜索仍能正常更新。保留写成功按当前页与已提交筛选刷新。新增成功/失败两条受控 Promise 用例；修复前旧成功结果覆盖 `kept` 为 `old-result`。详见交付报告 §19.1。
- [x] 写请求 pending 按操作标识清理。启用/禁用与发放凭据的 `finally` 只在本次 `opId` 仍为当前 pending 时清除；同一账号同种操作在恢复后再次发起，旧请求先结束也不会释放新 pending。用 `it.each` 对两条写路径复用同一时序，断言第三次触发不再发请求、新请求完成才释放。修复前旧请求结束把新 pending 清为 `null`。详见 §19.2。

**独立复核通过（`aa62e29`）**。账号页定向 Vitest **18 passed**，全量前端 Vitest **78 passed**，`pnpm type-check` 通过。`fef793a` 复现的两个恢复竞态已覆盖，旧 GET 的成功与失败均被丢弃，旧写请求只清理其自身操作状态。生产构建、后端与浏览器证据沿用交付报告 §16–§19。

## A11 题库练习进度与通过率

代码基线为 `aa62e29`，见 [实施方案与 Prompt](PROBLEMSET_PROGRESS_PLAN.md)。

- [x] 公开题库的可见性、排序及旧筛选保持。`my_practice_status` 仅显示本人进度，未登录为 null；按状态与其他条件联合筛选时先过滤再分页，`total` 与结果一致。`test_public_problems.py` 4 passed；匿名响应字段为 null、`Cache-Control: private, no-store`。状态与标签/难度联合过滤在 `test_problem_progress.py` 逐页断言（12 条已通过中 `tag=入门` 共 4 条，第 1/2 页各 2 条）。私有、草稿、归档题沿用既有公开过滤，不进入结果。
- [x] 本人状态按有效 AC 判定，覆盖零提交、首次待判、同题多 AC、AC 重判结果改变、最终 SE 保留旧结果和比赛排除。公开通过率按有效提交聚合，CE 计分母，管理员与禁用账号过滤。`test_problem_progress.py` 用 `effective_run_id` 夹具验证多 AC、AC→WA 降级、SE 保留旧 AC、比赛排除与待判算已尝试；`a11-stats` 期望 `submission_count=5`、`accepted_count=2`，root、禁用账号与比赛提交均排除，同一提交多代重判只计一次。
- [x] 登录显示进度，退出或切换账号立即撤下旧状态。迟到列表请求无法回填旧账号。浏览器走通登录、筛选、翻页和匿名题库。`ProblemsView.spec.ts` 5 passed 覆盖提交筛选回第 1 页、翻页/重试沿用已提交筛选、身份切换丢弃迟到响应、退出后清空个人筛选。Playwright 匿名→登录→已通过→第 2 页→退出 18 项断言全通过（截图见交付记录）。
- [x] 契约、OpenAPI 和前端类型同步，相关回归与构建有实测记录，留可回退提交。`docs/API_CONTRACT.md` §4.1/§4.2 已修订，`docs/openapi.json` 从真实应用重新导出并执行 `pnpm gen:api`；`test_public_problems.py` 4 passed、`test_problem_progress.py` 4 passed、`test_stats_rankings.py` 16 passed；全量前端 Vitest 83 passed，`pnpm type-check` 与 `pnpm build` 通过，ruff check/format 与 mypy 通过。未验项：完整 E2E、全量回归、压测、故障演练与 HTTPS 留到发版候选。

### A11R 题库快照与迟到会话响应补修

独立复核 `3d94f72`，既有后端定向 24 项、前端 Vitest 83 项、类型检查、Ruff check 与 mypy 通过。两处竞态均由定向用例复现，冻结依赖的 Ruff format --check 另发现 `problems.py` 需格式化。见 [补修 Prompt](PROBLEMSET_PROGRESS_PLAN.md#6-a11r-定向补修-prompt)。

- [x] 有效评测并发发布时，过滤、总数、列表行状态与公开计数使用同一读取快照；下一请求可见已提交的新结果。`test_list_response_uses_single_snapshot` 在题目行选取与聚合之间用独立事务把有效 AC 重判为 WA 并提交：基线返回 `total=1` 但行状态 `attempted`（断言失败）；修复后同一响应 `total=1`、`my_practice_status=solved`、`accepted_count=1`，下一次请求返回 `total=0` 且未筛选行状态为 `attempted`、`accepted_count=0`。
- [x] 旧账号筛选请求迟到的 401 不影响当前登录态；当前有效请求的会话错误仍会回到公开题库。`api/problems.spec.ts` 走实际 `apiFetch`/`listProblems` 替换网络响应：延迟模式下 401 抛给调用方且不触发全局处理器，默认列表与其他 API 仍触发。`ProblemsView.spec.ts` 覆盖旧身份迟到 401 保持新账号与列表、当前有效 401 清空登录态并移除个人筛选重新加载公开列表。
- [x] 题库、榜单与 HTTP 相关定向回归、格式检查和类型检查通过，保留可回退提交。后端 `test_problem_progress.py` 5 + `test_public_problems.py` 4 + `test_stats_rankings.py` 16 = **25 passed**；前端 Vitest **15 files / 88 passed**；`pnpm type-check`、`pnpm build`、`ruff check`、`ruff format --check`、`mypy app` 通过。整改提交见交付记录；未验项与 A11 相同，留到发版候选。

**独立复核通过（`1c4efe3`）**。隔离 PostgreSQL/Redis 上题库与榜单定向 **25 passed**，含并发重判前后快照断言。题库页面与 HTTP 定向 **10 passed**，全量前端 **88 passed**，类型检查、锁定版 Ruff 和 mypy 均通过。生产构建与浏览器证据沿用交付记录。

## A12 比赛后台选题与版本绑定

代码基线 `1c4efe3`，见 [实施方案与 Prompt](CONTEST_PROBLEM_PICKER_PLAN.md)。

- [x] 创建和编辑比赛可搜索、选题、选已发布版本、删题和调整顺序。私有已发布题可选；保存重开顺序与标号一致，单题可建赛。两页复用 `ContestProblemBindings.vue` 与 `contestBindings.ts`；选择器走管理题库（`status=published`，私有题保留），版本按需加载并标出当前发布。Playwright 走查搜索私有题→改选历史版本 v1→加第二题→上移→保存→重开，12/12 通过；服务端回读 `B#1 pid=2 vid=3`、`A#2 pid=1 vid=1`，顺序与标号一致。
- [x] 已绑定历史版本不会随新版本发布而变化；选题切换、删行和离开时，迟到响应不回填。已开始或已取消比赛仍按现有权限只读。`test_contest_binding_order_and_historical_version` 在发布新版本后确认比赛仍绑定旧 `version_id`；组件 Vitest 用受控 Promise 验证切题后旧版本响应被丢弃、上移/下移保留各行绑定。开始后编辑 409 `CONTEST_STARTED` 与取消后只读沿用既有 `test_admin_contest_create_publish_and_lock`。
- [x] 绑定编号全程精确；合法大编号的字符串可读写，旧整数请求兼容，非法范围返回 422。题目在建草稿后被归档则发布失败并保留草稿。`test_contest_binding_ids_accept_strings_and_legacy_ints` 用 `9007199254740993/9007199254740994` 验证字符串精确回读，旧 JSON 整数可用，`0/-1/越界/abc/1e3/0x10/01` 均 422；前端 `toContestProblemWrites` 直接输出字符串。`test_publish_rejects_archived_bound_problem_and_keeps_draft` 归档后发布返回 422 且状态仍为 draft。
- [x] 契约、OpenAPI、前端类型同步，定向回归、构建和浏览器走查有实测记录，保留可回退提交。`API_CONTRACT.md` §7.4 已补充十进制字符串约定，`docs/openapi.json` 从真实应用导出并执行 `pnpm gen:api`；`test_contests.py` 20 passed，前端 Vitest 17 files / 96 passed，`pnpm type-check`、`pnpm build`、Ruff check/format 与 mypy 通过；浏览器走查 12/12。未验项：完整 E2E、全量回归、压测、故障演练与 HTTPS 留到发版候选。

### A12R 切赛与历史绑定补修

复核 `10a5e7c`。既有比赛回归 20 项、前端 96 项、类型检查与静态门禁通过。三个补充组件用例复现下述时序，见 [补修 Prompt](CONTEST_PROBLEM_PICKER_PLAN.md#6-a12r-切赛与历史绑定补修-prompt)。

- [x] 切换比赛后，旧详情响应无法覆盖当前标题与绑定，旧表单不可提交。`AdminContestDetailView.spec.ts` 用挂起的 A GET 切到 B：B 展示后释放 A，标题与绑定仍为 B；B 详情返回前页面无“保存配置”。`load()` 每次切赛递增页面代次、清空旧 `contest` 与表单，旧成功/失败/finally 均不更新。
- [x] 保存、发布、取消的目标 ID 在发起时固定，具备确认、CSRF 和响应的有效性保护。切赛或卸载后尚未发出的操作失效。保存/发布/取消在发起时捕获 `targetId + pageSeq`，`store.write` 回调内于 CSRF 获取/刷新后、发送前复检；响应与 finally 仅更新仍拥有该操作的页面。用例覆盖：A 保存等待 CSRF 时切 B 不发 PATCH；取消确认挂起时切 B 不取消；已发送保存的迟到响应不覆盖 B。浏览器甲保存后回切仍显示 v1。
- [x] 重选同一题保持原绑定的历史版本，切换题目仍按原逻辑选版本。组件用例以已绑定 v1、当前发布 v2 重选同题，`versionId/versionNo` 保持 v1 且不重复请求版本；切换不同题仍清空旧版本并按当前发布预选，既有换题倒序响应与排序用例继续通过。服务端回读比赛甲 `A:1/1/v1`（重选并保存后未变）。

**独立复核通过（`d398937`）**。切赛与选题定向 Vitest **10 passed**，全量前端 **101 passed**，`pnpm type-check` 通过。构建和浏览器证据沿用交付记录。下一步按 A8.9 验证首个发版候选。

## A13 本机试用第一轮修订

代码基线 `d398937` 后的工作树，方案见 [LOCAL_TRIAL_REMEDIATION_PLAN.md](LOCAL_TRIAL_REMEDIATION_PLAN.md)。

- [x] 注册页点击与键盘统一走表单 submit，入口在第一次异步等待前占用 `loading`；确认密码框的 Enter 双入口已移除。注册慢请求期间连续 submit 只发一次 POST、只提示一次、只导航一次；失败后可重试。`AuthWriteGuards.spec.ts` 4 项覆盖注册、登录与设置。登录页移除密码框 Enter 双入口并加同一守卫。设置页保存资料/修改密码改为原生表单提交，在途时只发一次；离页后迟到成功不提示、不跳转。
- [x] 练习题目页受理后 URL 不变，原地显示本次提交结果；`InlineSubmissionResult` 只请求当前提交详情，不请求源码。显示排队/编译/运行/终态、判定、CPU/内存、通过测试点数（终态才显示 `通过 x/y`）、重判时的上次有效结果与「查看详情」。草稿、Monaco 内容与语言在结果区出现后保留。`ProblemDetailView.spec.ts` 9 项、`InlineSubmissionResult.spec.ts` 5 项覆盖受理不跳转、慢请求单 POST、切题丢弃旧结果、终态停止轮询与 401 归属。
- [x] 比赛题目页复用同一结果组件，详情链接走 `/contests/:id/submissions/:id`，请求只打比赛详情路由。切赛、切题、切账号或卸载后旧成功/错误/finally 不写当前页；等待 CSRF 或网络重试前复核账号、比赛、题目标号、语言和源码归属。浏览器比赛提交 URL 保持不变并显示 `通过 2/2`。
- [x] 幂等键语义：同一次操作（含网络失败重试、CSRF 刷新）复用原键；收到 202 后 `submitter.reset()`，相同源码再次主动提交获得新键。浏览器连续两次提交同一 C++ 源码得到不同编号（#4、#5）；Vitest 断言两次 POST 键不同、慢请求只发一次。
- [x] 演示题源文移除 `static.example.com/aplusb.png` 占位图与重复 `## 题目描述`，保留 A+B 正文；`seed-demo` 在隔离空库发布干净题面，重复执行返回「已是最新」且版本数仍为 1。`test_demo_content.py` 2 项断言无占位图/重复标题、数据包结构完整。首页删除「建设中（P2/P4 阶段交付）」并增加题库、比赛、排行榜入口。
- [x] 顶栏：品牌回首页，主导航为题库、比赛、提交记录、排行榜；账号菜单含个人中心、账号设置、退出登录；管理员组含题目/比赛/用户/运维。账号菜单支持 Esc 收起，选项点击后收起，390 px 无横向溢出，长昵称省略。退出在途只发一次，失败显示真实错误且允许重试。`AppNav.spec.ts` 5 项覆盖匿名/普通/管理员视角与退出。
- [x] 个人中心 `/profile` 保留本人统计、已通过题目与提交入口，并增加「账号设置」；公开页 `/users/:username` 权限与口径不变，只有本人显示设置入口。设置页路径 `/settings` 直达验证通过。
- [x] 管理写操作核对：题目保存/版本保存/发布/新建版本/上传/归档、比赛发布、批量重判、榜单重建、账号启停与重置凭据。已有逐行 pending、确认框、生命周期与目标 ID 保护保留；补齐题目详情各动作在途守卫与目标 ID 复核、比赛列表发布按行去重、取消报名守卫、运维重判/重建守卫与按钮禁用。
- [x] 验证：前端 Vitest **21 files / 118 passed**，`pnpm type-check` 通过，`pnpm build` 通过（Monaco chunk 告警沿用）；后端 Ruff check、`format --check`（114 files）、mypy（75 files）通过，`tests_unit` **51 passed**。真实 Windows go-judge v1.14.0：alice 练习 C++ AC（页内 `通过 2/2`，URL 不变，详情可用）与比赛题 AC（URL 不变，比赛详情链接可用）。完整后端全量、发版压测、故障演练与 Linux E2E 按下一发版候选集中执行。

## A13R A13 独立复核补修

代码基线 `0e217f3`。复核在基线上复现三条失败：迟到昵称 PATCH 把新账号 `user.id` 写回旧账号；后台题目卸载后归档确认仍调用一次；内联详情 404 后 6 秒内轮询 4 次。本轮按会话、后台动作、轮询修复，A13 历史证据保留。

- [x] 会话归属在 store 落实。`updateNickname`、`logout`、`changePassword` 在发起时捕获 `sessionSeq + 用户 ID`，首次取得 CSRF 后、CSRF 刷新重试前、写入 store 前复核；旧响应返回 `null/false`，不提示、不导航、不清理新会话。`ensureCsrf` 的旧 Promise 只清理自身，不释放新会话在途请求；旧 401 通过 `notifyUnauthorized:false` 先交调用方，只有当前会话 401 才 `expireSession()`。`authSession.spec.ts` **13 passed**：旧昵称 200 切到 B 后 `user.id` 仍为 B；旧 401 不注销 B 且不触发全局处理器；同账号重登旧响应作废；当前保存更新昵称、当前 401 清空登录态；换号后旧 403 不取新令牌、不重发，仅 1 次 PATCH；旧 CSRF finally 不释放新 Promise；旧退出/改密 200 与 401 均不清 B；正常退出/改密清空；当前 CSRF 失效只刷新并重试一次。
- [x] 后台题目操作在确认后、CSRF 后与发送前复核归属。`AdminProblemDetailView.vue` 以 `lifecycle + user ID + isAdmin + sessionGeneration + problemId` 绑定动作，版本动作再绑定 `versionId`；表单/文件/目标在发起时快照。路由复用切换题目时递增 lifecycle、清空旧表单并加载新目标；详情、版本列表与版本读取的迟到响应按目标丢弃。归档确认挂起后卸载 → `archiveProblem` 0 次；确认通过但 CSRF 挂起时切题 → 0 次；保存等待 CSRF 时切题 → `updateProblem` 0 次；上传返回时已切到版本 12 → 不发送草稿绑定；有效归档只调用一次，取消后可重试。`AdminProblemDetailView.spec.ts` **6 passed**，切题后页面显示 `Problem 2`。
- [x] 页内评测 403/404 收敛。`InlineSubmissionResult.vue` 对当前有效请求的 403/404 显示服务端文案并 `stop()`；6 秒推进与隐藏/可见切换不再发 GET。手动重试只发 GET，同一轮连点最多一个在途，再次 403/404 保持停止；短暂网络故障可按 2s/5s 恢复至 `FINISHED` 并停止；旧会话 401 不注销新账号，当前会话 401 仍按既有规则失效。`InlineSubmissionResult.spec.ts` **10 passed**（新增 403、404、手动重试、网络恢复、迟到 401 五项）。
- [x] 定向与全量门禁：`pnpm test` **23 files / 142 passed**；`pnpm type-check` 通过；`pnpm build` 通过（Monaco chunk 告警沿用）。后端本轮无改动，沿用 A13 的 `tests_unit` 51 passed、Ruff 114 文件、mypy 75 文件记录。
- [x] 浏览器边界：本轮未重启隔离栈，三个竞态由受控 Promise/假定时器确定性覆盖；A13 的真实 Windows go-judge 练习/比赛 AC 与页内结果证据继续有效。离页归档、404 轮询与换号迟到 401 的浏览器故障注入列为待跑项。

### A13R 收尾验收

- [x] 后台题目 A 新建草稿后挂起刷新，在题目 B 完成加载后释放旧响应。点击保存只调用 B 的版本 21，旧版本 12 未被加载。留在 A 的正向场景刷新后自动选中新建草稿。见 `AdminProblemDetailView.spec.ts`。
- [x] 用真实前端 HTTP 封装返回 401。离页及切号后的旧请求全局处理器调用 0 次，当前请求调用 1 次。见 `AdminProblemDetailView.spec.ts`。
- [x] 同账号重新登录时停止旧轮询并隐藏旧卡片，迟到 401 的会话清理调用为 0。练习继续保留草稿并可提交，新结果不被迟到的 202 覆盖。见 `InlineSubmissionResult.spec.ts` 和 `ProblemDetailView.spec.ts`。
- [x] `pnpm test` **23 files / 148 passed**，`pnpm type-check`、`pnpm build` 通过。
- [ ] 真实浏览器故障注入待验证。

## 正式版第一批 用户前台

- [x] 首页加载隔离库已有的入门题及比赛，链接可达。题库支持键盘搜索，已通过等状态可读，空列表提示调整筛选，浏览器拦截一次查询后可重试恢复。
- [x] 桌面 1440×900 走通题库、打开 A+B、Monaco 输入 C++、202 受理及原地 AC 2/2。390×844 保留原编辑器与本地草稿，提交后显示结果，继续作答可返回。
- [x] 手机尺寸报名后通过比赛题，202 与详情都走比赛路径。首页、题库、比赛、提交记录、练习榜和个人中心在 390 px 无页面横向溢出。
- [x] `pnpm test` 23 文件 / 148 项全绿，生产构建含类型检查通过。Playwright 使用 Windows 原生真实判题，控制台无未捕获页面错误。

## 正式版第二批 邮箱账号

- [x] 生产注册要求邮箱验证码。迁移前已有账号在升级及降级再升级后保留，仍可用户名登录。旧账号可在设置页使用当前密码和邮箱验证码绑定。
- [x] 并发发码只有一次 202，另一请求得到 429 和 `Retry-After`。验证码绑定会话和用途，限制错误次数，并验证过期和消费后失效。Redis 故障拒绝发码，SMTP 暂时失败可继续投递。
- [x] 已绑定、未知和禁用地址的找回申请共用 202 响应契约；未知和禁用地址不发找回邮件。成功重置撤销旧会话，使用原密码登录失败，新密码可用。公开资料不返回邮箱。
- [x] Playwright + 本机 SMTP 捕获器走通窄屏注册、老账号登录后绑定、窄屏找回密码。Vitest 覆盖发码连点、冷却和切换邮箱或会话后的迟到响应。
- [ ] 目标域名和正式 SMTP 服务商的 TLS、投递与垃圾箱检查，留到试运行环境。

## 正式版 整题 ZIP 导入 V1

- [x] 从题目管理下载示例和导入 ZIP。Playwright 验证坏包返回 422 且可重试，重新选包后返回 201，打开绑定两个测试点的私有草稿。
- [x] 登录态、管理员权限与 CSRF 校验。通过现有版本编辑及发布路径审核；导入先保持私有，不出现在公开题库。
- [x] 拒绝缺失测试点配对、额外脚本、无效 UTF-8、重复 JSON 键。重复和并发同编号只创建一份题目、草稿和测试集。
- [x] 后端定向 99 项、前端 154 项通过，类型和生产构建通过。示例以及可复制的 AI 出题提示词见 [整题 ZIP 规范](PROBLEM_PACKAGE.md)。

## 正式版 导入草稿批量发布

- [x] 题目列表可选本页和跨页的首次发布草稿。浏览器验证每页 20 条时跨页累积，再调为 100 条一次选中 80 道。390 px 视口无页面横向溢出。
- [x] 在隔离环境确认批量公开后，79 道题进入公开题库，1 道缺测试数据的题仍为私有草稿，并显示题目链接及原因。
- [x] 接口定向回归覆盖匿名与普通用户 404、缺 CSRF 403、无效及重复 ID 整批拒绝、错误版本不影响其他题、保留私有、并发重复选中只发布一次。题库与比赛共 55 项通过，后端单元 51 项通过。前端 164 项及生产构建通过。

## RC2 稳定性整改

- [x] RC2-001～006。Chromium 故障注入使 localStorage 拒绝保存，源码仍在且提示失败。匿名写代码并从作答页登录，返回后按题目 ID 恢复。确认清空后超过自动保存间隔仍没有键，可用「恢复原稿」取回。Vitest 验证隔离键、语言和路由切换、卸载及旧 Slug 草稿读取。模板只留语言骨架。
- [x] RC2-007～011。真实浏览器完成报名、撤销、再报名，页面跨过开始边界自动开放题面，真实提交 AC 后观察到榜单自动 GET。组件验证未保存配置拦截发布、保存期间不发送发布或取消、榜单结算后不再定时请求。
- [x] RC2-012～016。浏览器验证样例及自定义输入，修改输入立即标记上一次结果，下一次完成后清除标记。页面展示运行限额，语言下拉只列启用且平台支持的交集。真实 Redis 回归确认启动与执行截止及迟到结果丢弃。真实 PostgreSQL 回归确认前 50 条未投递时仍重投第 51 条，复跑无重复发件箱事件。
- [x] RC2-017 单 Worker 混合点验。试运行执行期间，正式提交 62 ms 受理、观察到 QUEUED、2.28 秒到首轮 AC。Worker 暂停超过等待预算时，试运行于 85.41 秒显示 FAILED，Worker 恢复后仍为 FAILED。持续混合负载留候选容量验证。
- [x] RC2-018～024、026。题库使用统一会话失效入口，请求带会话代次与超时，关键列表与轮询离页取消。浏览器验证返回保留已提交筛选、200 HTML 返回协议提示以及重试恢复。管理写经过 CSRF 刷新入口，测试集绑定发送字符串，题管标题有链接，重判按同请求内容保留幂等键。后端回归覆盖原批次重放与绑定整数兼容，前端覆盖迟到响应及在途 CSRF 换账号等回归。
- [ ] RC2-025。不同进程同写目标库与测试数据目录的恢复并发门禁待验证。运维继续按现有单进程恢复约束执行。
- [ ] RC2-027。在实际反向代理拓扑使用两受控来源验证限流隔离和可信转发配置。
- [ ] 发版候选专项。Windows 原生判题完整矩阵、长时容量与生产拓扑测试仍需独立签收。

## 本机草稿和 Markdown 题面

- [x] 默认静默保存，关页重开原样恢复，编辑区移除清空操作。回归覆盖存储失败、旧稿恢复和撤销、匿名登录接续及空源码。
- [x] 一篇 Markdown 自定义章节，样例可插在正文任意独立段落，旧题与旧版 ZIP 兼容。Chromium 验证导入、插入样例、预览、保存、发布及 390 px 页面。
- [x] 行内 `$15$` 与独立公式正常显示，代码中的美元符号保留，坏公式不影响其余内容。前端 179 项、后端定向 62 项与真实浏览器 15 项通过。
